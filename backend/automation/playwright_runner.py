from __future__ import annotations

import asyncio
import os
import re
import tempfile
import httpx
from pathlib import Path
import hashlib
import os
from typing import Iterable

from backend.config import config
from backend.llm.client import llm_client
from backend.llm.tasks import LLMTask
from backend.services.resume_parser import parse_resume_text


async def _launch_context():
    from playwright.async_api import async_playwright

    pw = await async_playwright().start()

    # Prefer attaching to an already-open Chrome session if remote debugging is enabled.
    try:
        async with httpx.AsyncClient(timeout=2.0) as client:
            await client.get("http://127.0.0.1:9222/json/version")
        browser = await pw.chromium.connect_over_cdp("http://127.0.0.1:9222")
        if browser.contexts:
            return browser.contexts[0]
    except Exception:
        pass

    # Try the real Chrome profile first so the user can see the browser/session.
    try:
        return await pw.chromium.launch_persistent_context(
            user_data_dir=config.chrome_user_data_dir,
            headless=config.automation_headless,
            executable_path=config.chrome_executable_path,
            args=[f"--profile-directory={config.chrome_profile_name}", "--no-sandbox"],
        )
    except Exception:
        # If the profile is already open in another Chrome window, fall back to a temp profile.
        try:
            temp_dir = tempfile.mkdtemp(prefix="autoapply-profile-")
            return await pw.chromium.launch_persistent_context(
                user_data_dir=temp_dir,
                headless=config.automation_headless,
                executable_path=config.chrome_executable_path,
                args=["--no-sandbox"],
            )
        except Exception:
            # Final fallback: normal browser + context.
            browser = await pw.chromium.launch(
                headless=config.automation_headless,
                executable_path=config.chrome_executable_path,
                args=["--no-sandbox"],
            )
            return await browser.new_context()


async def capture_application_screenshot(job_id: str, page, out_dir: str = "./data/screenshots") -> str:
    os.makedirs(out_dir, exist_ok=True)
    file_path = os.path.join(out_dir, f"job-{job_id}-{int(asyncio.get_event_loop().time() * 1000)}.png")
    await page.screenshot(path=file_path, full_page=True)
    return file_path


async def _click_first_visible(page, selectors: Iterable[str], timeout_ms: int = 1500) -> bool:
    for selector in selectors:
        try:
            print(f"linkedin_runner: trying selector {selector}")
            loc = page.locator(selector).first
            if await asyncio.wait_for(loc.count(), timeout=1.0) == 0:
                continue
            if await asyncio.wait_for(loc.is_visible(), timeout=1.0):
                await asyncio.wait_for(loc.evaluate("(el) => el.click()"), timeout=2.0)
                return True
        except Exception:
            continue
    return False


async def _click_by_js_text(page, keywords: Iterable[str]) -> bool:
    try:
        js = '''(keywords) => {
            const esc = (s) => s.replace(/[-/\\^$*+?.()|[\]{}]/g,'\\$&');
            const re = new RegExp(keywords.map(k => esc(k)).join('|'), 'i');
            const nodes = Array.from(document.querySelectorAll('*'));
            for (const n of nodes) {
                try {
                    const text = (n.innerText || '').trim();
                    if (text && re.test(text) && n.offsetParent !== null) {
                        n.click();
                        return true;
                    }
                } catch(e){}
            }
            return false;
        }'''
        return await page.evaluate(js, list(keywords))
    except Exception:
        return False


async def _fill_visible_inputs(page, resume_file_path: str | None) -> None:
    # Fill obvious visible fields if present.
    field_map = [
        (['input[type="tel"]', 'input[name*="phone" i]', 'input[aria-label*="phone" i]'], lambda: os.getenv("AUTOAPPLY_PHONE", "")),
        (['input[type="email"]', 'input[name*="email" i]', 'input[aria-label*="email" i]'], lambda: os.getenv("AUTOAPPLY_EMAIL", "")),
        (['input[name*="name" i]', 'input[aria-label*="name" i]'], lambda: os.getenv("AUTOAPPLY_NAME", "Ayush H")),
    ]
    for selectors, value_fn in field_map:
        try:
            value = value_fn()
            if not value:
                continue
            for selector in selectors:
                loc = page.locator(selector).first
                if await loc.count() and await loc.is_visible():
                    try:
                        await loc.fill(value)
                        break
                    except Exception:
                        continue
        except Exception:
            continue

    if resume_file_path:
        try:
            file_input = page.locator('input[type="file"]').first
            if await file_input.count() and await file_input.is_visible():
                await file_input.set_input_files(resume_file_path)
        except Exception:
            pass


def _looks_like_question_clue(clue: str) -> bool:
    text = (clue or "").lower()
    if "?" in text:
        return True
    return any(
        keyword in text
        for keyword in [
            "question",
            "describe",
            "explain",
            "why",
            "motivat",
            "cover letter",
            "salary",
            "compensation",
            "expected",
            "notice period",
            "start date",
            "available",
            "work authorization",
            "authorized",
            "sponsor",
            "visa",
            "relocat",
            "travel",
            "clearance",
            "hybrid",
            "remote",
            "willing",
            "years of experience",
            "years",
        ]
    )


def _match_option_label(answer: str, options: Iterable[str]) -> str | None:
    normalized_answer = re.sub(r"\s+", " ", (answer or "").strip().lower())
    if not normalized_answer:
        return None

    cleaned_options = []
    for option in options:
        cleaned = re.sub(r"\s+", " ", (option or "").strip())
        if cleaned:
            cleaned_options.append(cleaned)

    if not cleaned_options:
        return None

    exact_matches = [option for option in cleaned_options if normalized_answer == option.lower()]
    if exact_matches:
        return exact_matches[0]

    for option in cleaned_options:
        normalized_option = option.lower()
        if normalized_answer in normalized_option or normalized_option in normalized_answer:
            return option

    yes_tokens = {"yes", "y", "true", "agree", "approved", "accept", "accepted", "sure"}
    no_tokens = {"no", "n", "false", "disagree", "decline", "rejected"}
    if normalized_answer in yes_tokens:
        for option in cleaned_options:
            if option.lower() in {"yes", "yes, i do", "yes, i am", "yes -", "true"} or option.lower().startswith("yes"):
                return option
    if normalized_answer in no_tokens:
        for option in cleaned_options:
            if option.lower() in {"no", "no, i do not", "no, i am not", "false"} or option.lower().startswith("no"):
                return option

    return None


async def _describe_control(page, control) -> str:
    try:
        return await control.evaluate(
            """(el) => {
                const parts = [];
                const push = (value) => {
                    const text = (value || '').toString().replace(/\s+/g, ' ').trim();
                    if (text && !parts.includes(text)) {
                        parts.push(text);
                    }
                };
                const attr = (name) => el.getAttribute ? el.getAttribute(name) : '';
                push(attr('aria-label'));
                push(attr('placeholder'));
                push(attr('name'));
                push(attr('id'));
                const id = attr('id');
                if (id) {
                    const label = document.querySelector(`label[for="${CSS.escape(id)}"]`);
                    if (label) {
                        push(label.innerText || label.textContent || '');
                    }
                }
                let node = el;
                for (let i = 0; node && i < 4; i += 1, node = node.parentElement) {
                    if (node.tagName === 'FIELDSET') {
                        const legend = node.querySelector('legend');
                        if (legend) {
                            push(legend.innerText || legend.textContent || '');
                        }
                    }
                    const headings = node.querySelectorAll ? node.querySelectorAll('h1,h2,h3,h4,[role="heading"]') : [];
                    headings.forEach((heading) => push(heading.innerText || heading.textContent || ''));
                    const text = (node.innerText || node.textContent || '').trim();
                    if (text && text.length < 500) {
                        push(text);
                    }
                }
                return parts.join(' | ');
            }"""
        )
    except Exception:
        return ""


async def _answer_easy_apply_questions(page, resume_file_path: str | None, job_id: str | None = None) -> tuple[bool, list[str]]:
    try:
        raw_text = ""
        parsed = {}
        if resume_file_path:
            try:
                resume_path = Path(resume_file_path)
                if resume_path.exists():
                    raw_text = resume_path.read_text(errors="ignore")
                    parsed, _ = await parse_resume_text(raw_text)
            except Exception:
                parsed = {}

        root = page.locator('[role="dialog"]').first
        try:
            if not await root.count():
                root = page
        except Exception:
            root = page

        controls = await root.locator('input, textarea, select').all()
        answered_any = False
        pending_questions: list[str] = []

        try:
            radio_controls = await root.locator('input[type="radio"]').all()
            radio_groups: dict[str, list] = {}
            for radio in radio_controls:
                try:
                    if not await radio.is_visible():
                        continue
                    group_key = (await radio.get_attribute('name')) or (await radio.get_attribute('id')) or f'radio-{id(radio)}'
                    radio_groups.setdefault(group_key, []).append(radio)
                except Exception:
                    continue

            for radios in radio_groups.values():
                if len(radios) < 2:
                    continue
                option_texts: list[str] = []
                for radio in radios:
                    try:
                        option_text = await _describe_control(page, radio)
                        if option_text:
                            option_texts.append(option_text)
                    except Exception:
                        continue

                question_text = ' | '.join(option_texts)
                if not _looks_like_question_clue(question_text):
                    continue

                prompt = (
                    "Choose the best option for the application question using the resume.\n"
                    f"Resume:\n{(raw_text or '')[:2500]}\n\n"
                    f"Parsed resume:\n{parsed}\n\n"
                    f"Question or option text:\n{question_text}\n\n"
                    f"Options:\n" + "\n".join(f"- {text}" for text in option_texts if text)
                )
                try:
                    answer = await llm_client.complete(
                        LLMTask.ANSWER_QUESTION,
                        prompt,
                        system="Return only the option text or a short yes/no answer.",
                    )
                except Exception:
                    answer = ""
                answer = (answer or '').strip()
                matched = _match_option_label(answer, option_texts)
                selected_radio = None
                if matched:
                    for radio in radios:
                        try:
                            radio_text = await _describe_control(page, radio)
                        except Exception:
                            radio_text = ''
                        if matched.lower() in radio_text.lower() or radio_text.lower() in matched.lower():
                            selected_radio = radio
                            break
                elif answer.lower().startswith('y'):
                    for radio in radios:
                        try:
                            radio_text = await _describe_control(page, radio)
                        except Exception:
                            radio_text = ''
                        if radio_text.lower().startswith('yes'):
                            selected_radio = radio
                            break

                if selected_radio is not None:
                    try:
                        await selected_radio.click()
                        answered_any = True
                    except Exception:
                        pending_questions.append(question_text)
                elif _looks_like_question_clue(question_text):
                    pending_questions.append(question_text)
        except Exception:
            pass

        for control in controls:
            try:
                if not await control.is_visible():
                    continue

                tag = (await control.evaluate('(el) => el.tagName')).lower()
                input_type = ((await control.get_attribute('type')) or '').lower()
                name_attr = (await control.get_attribute('name')) or ''
                id_attr = (await control.get_attribute('id')) or ''
                placeholder = (await control.get_attribute('placeholder')) or ''
                aria = (await control.get_attribute('aria-label')) or ''
                clue = ' '.join([name_attr, id_attr, placeholder, aria]).strip().lower()
                question_text = await _describe_control(page, control)
                question_text = question_text or clue

                if input_type in {'hidden', 'file', 'submit', 'button', 'image'}:
                    continue

                if any(token in clue for token in ['email', 'e-mail', 'phone', 'mobile', 'contact', 'name', 'first name', 'last name']):
                    continue

                is_question = _looks_like_question_clue(question_text)
                if tag == 'textarea' or (tag == 'input' and input_type in {'text', 'search', 'tel', 'url', 'number'}) or tag == 'select':
                    if not is_question and tag == 'input' and input_type not in {'number'}:
                        continue

                    options: list[str] = []
                    if tag == 'select':
                        try:
                            options = await control.locator('option').all_inner_texts()
                        except Exception:
                            options = []

                    prompt = (
                        "Answer the application question using the resume.\n"
                        f"Resume:\n{(raw_text or '')[:2500]}\n\n"
                        f"Parsed resume:\n{parsed}\n\n"
                        f"Question:\n{question_text}\n"
                    )
                    if options:
                        prompt += "\nOptions:\n" + "\n".join(f"- {opt}" for opt in options if opt)

                    try:
                        answer = await llm_client.complete(
                            LLMTask.ANSWER_QUESTION,
                            prompt,
                            system="Return only the answer text. If options are provided, pick one option exactly.",
                        )
                    except Exception:
                        answer = ""

                    answer = (answer or '').strip()
                    if not answer:
                        pending_questions.append(question_text)
                        continue

                    if tag == 'select':
                        matched = _match_option_label(answer, options)
                        try:
                            if matched:
                                await control.select_option(label=matched)
                            else:
                                await control.select_option(label=answer)
                            answered_any = True
                            continue
                        except Exception:
                            pending_questions.append(question_text)
                            continue

                    try:
                        await control.fill(answer)
                        answered_any = True
                        continue
                    except Exception:
                        try:
                            await control.evaluate('(el, value) => { el.value = value; el.dispatchEvent(new Event("input", { bubbles: true })); el.dispatchEvent(new Event("change", { bubbles: true })); }', answer)
                            answered_any = True
                            continue
                        except Exception:
                            pending_questions.append(question_text)
                            continue

                if input_type in {'checkbox'} or tag in {'checkbox'} or await control.get_attribute('role') in {'checkbox'}:
                    label_text = await _describe_control(page, control)
                    prompt = (
                        "Choose the best option for the application question using the resume.\n"
                        f"Resume:\n{(raw_text or '')[:2500]}\n\n"
                        f"Parsed resume:\n{parsed}\n\n"
                        f"Question or option text:\n{label_text}\n"
                    )
                    try:
                        answer = await llm_client.complete(
                            LLMTask.ANSWER_QUESTION,
                            prompt,
                            system="Return only the option text or a short yes/no answer.",
                        )
                    except Exception:
                        answer = ""
                    answer = (answer or '').strip()
                    if not answer:
                        if is_question:
                            pending_questions.append(question_text)
                        continue

                    normalized_answer = answer.lower()
                    should_select = normalized_answer.startswith('y') or normalized_answer in {'true', 'yes', 'agree', 'accept', 'accepted'}
                    if input_type == 'checkbox' and not should_select:
                        continue

                    if should_select:
                        try:
                            await control.click()
                            answered_any = True
                            continue
                        except Exception:
                            pending_questions.append(question_text)
                            continue

                    matched = _match_option_label(answer, [label_text])
                    if matched:
                        try:
                            await control.click()
                            answered_any = True
                            continue
                        except Exception:
                            pending_questions.append(question_text)
                            continue

                    if is_question:
                        pending_questions.append(question_text)
            except Exception:
                continue

        return answered_any, pending_questions
    except Exception:
        return False, []


async def _handle_easy_apply_modal(page, resume_file_path: str | None, pause_ms: int = 0, job_id: str | None = None) -> tuple[bool, str]:
    """Try to walk the LinkedIn Easy Apply modal until submission or failure."""
    try:
        print("linkedin_runner: entering easy apply modal")
        selector_trace = []
        await _fill_visible_inputs(page, resume_file_path)
        steps = 0
        max_steps = 16
        while steps < max_steps:
            steps += 1
            print(f"linkedin_runner: modal step {steps}")
            if pause_ms:
                await page.wait_for_timeout(pause_ms)

            answered_any, pending_questions = await _answer_easy_apply_questions(page, resume_file_path, job_id)
            if answered_any:
                print(f"linkedin_runner: answered easy apply questions; pending={len(pending_questions)}")
                continue
            if pending_questions:
                print(f"linkedin_runner: pending questions require review: {pending_questions[:3]}")
                return False, f"pending questions require review: {pending_questions[0][:160]}"

            # Try a broader set of controls: buttons, role=button, div/span anchors.
            selectors = [
                'button:has-text("Submit application")',
                'button:has-text("Submit")',
                '[role="button"]:has-text("Submit")',
                'div[role="button"]:has-text("Submit")',
                'span:has-text("Submit")',
                '*:has-text("Submit application")',
                '*:has-text("Submit")',
                'button:has-text("Review")',
                'button:has-text("Apply")',
                '[role="button"]:has-text("Apply")',
                'a:has-text("Apply")',
                '*:has-text("Apply")',
                'button:has-text("Continue")',
                'button:has-text("Done")',
                'button:has-text("Send application")',
                'a:has-text("Submit application")',
                'a:has-text("Submit")',
            ]
            selector_trace.append({"step": steps, "selectors": selectors})
            clicked = await _click_first_visible(page, selectors)

            if clicked:
                clicked_text = ""
                try:
                    # Try to find a matching final control's text across possible elements.
                    candidates = await page.locator(
                        'button:has-text("Submit") , [role="button"]:has-text("Submit") , a:has-text("Submit") , span:has-text("Submit")'
                    ).all_inner_texts()
                    clicked_text = (candidates[0].lower() if candidates else '')
                except Exception:
                    clicked_text = ''
                if any(keyword in clicked_text for keyword in ["submit", "done", "send application"]):
                    return True, f"clicked final control: {clicked_text or 'submit'}"
                continue

            if not clicked:
                try:
                    visible_buttons = await page.locator('button:visible').all_inner_texts()
                    visible_links = await page.locator('a:visible').all_inner_texts()
                    print(f"linkedin_runner: visible buttons={visible_buttons[:12]} links={visible_links[:12]}")
                except Exception:
                    pass
                # Some flows put buttons in anchors or divs.
                selectors2 = [
                    'a:has-text("Submit application")',
                    'a:has-text("Submit")',
                    'a:has-text("Review")',
                    'a:has-text("Apply")',
                    'a:has-text("Continue")',
                    'a:has-text("Done")',
                    '*:has-text("Continue")',
                    '*:has-text("Review")',
                    '*:has-text("Done")',
                ]
                selector_trace.append({"step": steps, "selectors": selectors2})
                clicked = await _click_first_visible(page, selectors2)

                if clicked:
                    continue

            if not clicked:
                # Try a JS-based text click fallback for elements that are not standard
                # buttons/anchors (LinkedIn uses div/span controls in some flows).
                try:
                    js_targets = ["Submit application", "Submit", "Send application", "Apply", "Continue", "Review", "Done"]
                    selector_trace.append({"step": steps, "js_click_targets": js_targets})
                    js_clicked = await _click_by_js_text(page, js_targets)
                    if js_clicked:
                        # allow modal to advance and continue loop
                        continue
                except Exception:
                    pass
                # try keyboard fallbacks: Enter / Space / Tab+Enter
                try:
                    await page.keyboard.press('Enter')
                    await page.wait_for_timeout(500)
                    # if modal advanced, continue loop
                    continue
                except Exception:
                    pass
                try:
                    await page.keyboard.press('Space')
                    await page.wait_for_timeout(500)
                    continue
                except Exception:
                    pass
                try:
                    await page.keyboard.press('Tab')
                    await page.keyboard.press('Enter')
                    await page.wait_for_timeout(500)
                    continue
                except Exception:
                    pass
                # try a shadow DOM aware click (search text inside shadow roots)
                try:
                    shadow_js = '''(keywords) => {
                        const esc = (s) => s.replace(/[-/\\^$*+?.()|[\]{}]/g,'\\$&');
                        const re = new RegExp(keywords.map(k => esc(k)).join('|'), 'i');
                        function walk(node){
                            if(!node) return null;
                            if(node.shadowRoot){
                                const found = walk(node.shadowRoot);
                                if(found) return found;
                            }
                            const children = node.children || [];
                            for(const c of children){
                                try{
                                    const text = (c.innerText||'').trim();
                                    if(text && re.test(text) && c.offsetParent!==null){
                                        c.click();
                                        return true;
                                    }
                                }catch(e){}
                                const deeper = walk(c);
                                if(deeper) return deeper;
                            }
                            return null;
                        }
                        return walk(document);
                    }'''
                    shadow_clicked = await page.evaluate(shadow_js, list(js_targets))
                    if shadow_clicked:
                        continue
                except Exception:
                    pass
                # If we cannot click anything, persist diagnostics then stop so caller can inspect the page.
                try:
                    out_dir = os.path.join('data', 'diag', job_id or 'unknown')
                    os.makedirs(out_dir, exist_ok=True)
                    # full page html
                    try:
                        page_html = await page.content()
                        Path(os.path.join(out_dir, 'page.html')).write_text(page_html, errors='ignore')
                    except Exception:
                        pass
                    # try to save dialog outerHTML
                    try:
                        dialog = page.locator('[role="dialog"]').first
                        if await dialog.count():
                            outer = await dialog.evaluate('(el) => el.outerHTML')
                            Path(os.path.join(out_dir, 'modal.html')).write_text(outer, errors='ignore')
                        else:
                            outer = await page.evaluate('() => { const els = Array.from(document.querySelectorAll("*")).filter(e => getComputedStyle(e).position === "fixed"); return els.length ? els[0].outerHTML : ""; }')
                            if outer:
                                Path(os.path.join(out_dir, 'modal.html')).write_text(outer, errors='ignore')
                    except Exception:
                        pass
                    # screenshot
                    try:
                        await page.screenshot(path=os.path.join(out_dir, 'screenshot.png'), full_page=True)
                    except Exception:
                        pass
                    # selector trace
                    try:
                        import json as _json
                        Path(os.path.join(out_dir, 'selector_trace.json')).write_text(_json.dumps(selector_trace, indent=2), errors='ignore')
                    except Exception:
                        pass
                except Exception:
                    pass
                return False, "no next/review/submit controls found"

        # persist diagnostics on step-limit failure
        try:
            out_dir = os.path.join('data', 'diag', job_id or 'unknown')
            os.makedirs(out_dir, exist_ok=True)
            try:
                page_html = await page.content()
                Path(os.path.join(out_dir, 'page.html')).write_text(page_html, errors='ignore')
            except Exception:
                pass
            try:
                dialog = page.locator('[role="dialog"]').first
                if await dialog.count():
                    outer = await dialog.evaluate('(el) => el.outerHTML')
                    Path(os.path.join(out_dir, 'modal.html')).write_text(outer, errors='ignore')
                else:
                    outer = await page.evaluate('() => { const els = Array.from(document.querySelectorAll("*")).filter(e => getComputedStyle(e).position === "fixed"); return els.length ? els[0].outerHTML : ""; }')
                    if outer:
                        Path(os.path.join(out_dir, 'modal.html')).write_text(outer, errors='ignore')
            except Exception:
                pass
            try:
                await page.screenshot(path=os.path.join(out_dir, 'screenshot.png'), full_page=True)
            except Exception:
                pass
            try:
                import json as _json
                Path(os.path.join(out_dir, 'selector_trace.json')).write_text(_json.dumps(selector_trace, indent=2), errors='ignore')
            except Exception:
                pass
        except Exception:
            pass
        return False, "step limit reached before submission"
    except Exception as e:
        return False, f"modal flow error: {e}"


async def run_linkedin_application(job: dict, resume: dict, resume_file_path: str | None = None) -> dict:
    """Open a job page, attempt to click apply/submit, and capture evidence.

    The runner is conservative but force-submit aware: if `automation_force_submit`
    is enabled, it will treat clicking an apply selector as a submission.
    """
    context = None
    page = None
    screenshot = None
    applied = False
    message = ""

    try:
        context = await _launch_context()
        pages = context.pages
        page = pages[0] if pages else await context.new_page()
        print(f"linkedin_runner: opening {job.get('url')}")
        await page.goto(job.get("url"), wait_until="domcontentloaded", timeout=45000)
        try:
            await page.wait_for_load_state("domcontentloaded", timeout=10000)
        except Exception:
            pass
        await page.bring_to_front()

        screenshot = await capture_application_screenshot(job.get("id") or "unknown", page)
        message = "Opened job page and captured screenshot."

        url = (page.url or "").lower()
        force_submit = bool(getattr(config, "automation_force_submit", False))
        pause_ms = int(getattr(config, "automation_pause_after_submit_seconds", 0) or 0) * 1000

        # Best effort: if there is a file input, upload resume first.
        if resume_file_path:
            await _fill_visible_inputs(page, resume_file_path)

        # Try the main Easy Apply button.
        clicked_easy = await _click_first_visible(page, [
            'button:has-text("Easy Apply")',
            'a:has-text("Easy Apply")',
            'button[aria-label*="Easy Apply" i]',
            'a[aria-label*="Easy Apply" i]',
            'button:has-text("Apply now")',
            'button:has-text("Apply")',
            'a:has-text("Apply now")',
            'a:has-text("Apply")',
        ])

        if clicked_easy:
            print("linkedin_runner: clicked easy apply")
            await page.wait_for_timeout(1500)
            # If clicking Easy Apply navigated away from linkedin, treat as external flow.
            try:
                new_url = (page.url or "").lower()
            except Exception:
                new_url = url

            if new_url and "linkedin.com" not in new_url:
                print(f"linkedin_runner: external redirect to {new_url}")
                try:
                    applied, ext_message = await _handle_external_application(page, resume, resume_file_path)
                    message = f"external application flow: {ext_message}"
                except Exception as e:
                    screenshot = await capture_application_screenshot(job.get("id") or "unknown", page)
                    message = f"external application flow detected and handler failed: {e}"
                    applied = False
            else:
                applied, message = await _handle_easy_apply_modal(page, resume_file_path, pause_ms=pause_ms, job_id=job.get("id") if job else None)
            print(f"linkedin_runner: modal result applied={applied} message={message}")
        else:
            print("linkedin_runner: easy apply button not found")

        # For LinkedIn pages, allow force-submit only if the modal flow reached a submit click,
        # or we have very strong evidence the submission completed.
        if not applied and "linkedin.com" in url and force_submit:
            if any(k in (await page.content()).lower() for k in ["application submitted", "we received your application", "thank you for applying", "application sent"]):
                applied = True
                message = "LinkedIn submission confirmation detected."

        if applied and pause_ms > 0:
            try:
                await page.wait_for_timeout(pause_ms)
            except Exception:
                pass

        # Always take a final screenshot on success.
        if applied:
            try:
                screenshot = await capture_application_screenshot(job.get("id") or "unknown", page)
            except Exception:
                pass

        return {"status": "ok", "message": message, "screenshot": screenshot, "applied": applied}

    except Exception as e:
        try:
            if page:
                screenshot = await capture_application_screenshot(job.get("id") or "unknown", page)
        except Exception:
            pass
        return {"status": "error", "message": str(e), "screenshot": screenshot, "applied": False}

    finally:
        if context:
            try:
                await context.close()
            except Exception:
                pass


async def _handle_external_application(page, resume: dict, resume_file_path: str | None) -> tuple[bool, str]:
    """Attempt to handle non-LinkedIn application flows: detect forms, map fields, fill from resume or LLM, and submit."""
    try:
        # parse resume text if available
        parsed = {}
        raw_text = None
        if resume_file_path:
            try:
                p = Path(resume_file_path)
                raw_text = ""
                if p.exists():
                    raw_text = p.read_text(errors="ignore")
                    parsed, _ = await parse_resume_text(raw_text)
            except Exception:
                parsed = {}

        # build candidate values
        candidates = {
            "name": parsed.get("name") if isinstance(parsed, dict) else None,
            "email": parsed.get("email") if isinstance(parsed, dict) else os.getenv("AUTOAPPLY_EMAIL", None),
            "phone": parsed.get("phone") if isinstance(parsed, dict) else os.getenv("AUTOAPPLY_PHONE", None),
        }

        # find forms on the page
        forms = await page.locator('form').all()
        if not forms:
            # try to detect inputs globally
            inputs = await page.locator('input,textarea,select').all()
        else:
            inputs = await forms[0].locator('input,textarea,select').all()

        missing = []
        # iterate inputs and attempt mapping
        for inp in inputs:
            try:
                if not await inp.is_visible():
                    continue
                tag = await inp.evaluate('(el) => el.tagName')
                itype = await inp.get_attribute('type')
                name_attr = (await inp.get_attribute('name')) or ''
                id_attr = (await inp.get_attribute('id')) or ''
                placeholder = (await inp.get_attribute('placeholder')) or ''
                aria = (await inp.get_attribute('aria-label')) or ''
                label = ''
                if id_attr:
                    try:
                        lbl = await page.locator(f'label[for="{id_attr}"]').first.inner_text(timeout=500)
                        label = lbl
                    except Exception:
                        label = ''
                clue = ' '.join([name_attr, id_attr, placeholder, aria, label]).lower()

                # file upload
                if itype == 'file' or (tag.lower() == 'input' and itype == 'file'):
                    if resume_file_path:
                        await inp.set_input_files(resume_file_path)
                    continue

                # map by clue
                value = None
                if any(k in clue for k in ['email', 'e-mail']):
                    value = candidates.get('email')
                elif any(k in clue for k in ['phone', 'mobile', 'contact']):
                    value = candidates.get('phone')
                elif any(k in clue for k in ['name', 'full name', 'first name', 'last name']):
                    value = candidates.get('name')
                elif any(k in clue for k in ['cover', 'message', 'why', 'motivat']):
                    # ask LLM to write a short cover answer
                    try:
                        prompt = f"Given the resume:\n{(raw_text or '')[:2000]}\nWrite a short (1-2 sentences) cover answer for why the candidate is a fit." 
                        cover = await llm_client.complete(LLMTask.WRITE_COVER_LETTER, prompt, system="You are a helpful assistant writing concise application answers.")
                        value = cover.strip()[:1000]
                    except Exception:
                        value = ''
                else:
                    # try general LLM answer for arbitrary field label
                    try:
                        prompt = f"Resume:\n{(raw_text or '')[:2000]}\nField label: {clue}\nProvide a short value for this field based on the resume." 
                        val = await llm_client.complete(LLMTask.ANSWER_QUESTION, prompt, system="Answer concisely")
                        value = val.strip()
                    except Exception:
                        value = ''

                if value:
                    try:
                        if tag.lower() == 'select':
                            # try to select option containing value
                            await inp.select_option(label=value)
                        else:
                            await inp.fill(value)
                    except Exception:
                        try:
                            await inp.evaluate('(el, v) => el.value = v', value)
                        except Exception:
                            pass
                else:
                    # record missing field for user review
                    missing.append({'name': name_attr or id_attr or placeholder or aria or label, 'clue': clue})
            except Exception:
                continue

        # attempt to click submit within form
        submitted = False
        try:
            # try common submit buttons within form
            if forms:
                btn = forms[0].locator('button[type="submit"], input[type="submit"], button:has-text("Submit"), button:has-text("Apply"), *:has-text("Apply")').first
                if await btn.count() and await btn.is_visible():
                    await btn.evaluate('(el) => el.click()')
                    submitted = True
            else:
                # global click
                clicked = await _click_first_visible(page, ['button:has-text("Submit")','button:has-text("Apply")','*:has-text("Apply")','*:has-text("Submit")'])
                if clicked:
                    submitted = True
        except Exception:
            submitted = False

        # wait and detect success
        await page.wait_for_timeout(1500)
        content = (await page.content()).lower() if page else ''
        success = any(k in content for k in ["application submitted", "thank you for applying", "we received your application", "application sent", "thank you"]) or submitted

        if success:
            return True, "external flow submitted or success detected"
        else:
            return False, f"external flow not submitted; missing_fields={len(missing)}"
    except Exception as e:
        return False, f"external handler error: {e}"
