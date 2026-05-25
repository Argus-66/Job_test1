# AutoApply — Local Autonomous Job Application Platform (Working Copy)

This workspace is the beginning of the AutoApply platform. Below are the recorded setup answers and next steps.

## User Setup Answers

- LinkedIn: https://www.linkedin.com/in/ayush-h-541948252/
- Chrome user data dir: /home/argus/.config/google-chrome/Profile 1 (Profile name: Ayush)
- Gmail: ayushhdev66@gmail.com
- Minimum salary: 10L (lakhs INR)
- Target salary: 15L+ (lakhs INR)
- Work authorization: India (prefers remote roles)
- Platforms to apply: linkedin, wellfound, indeed, foundit, weworkremotely, flexjobs, remote.co, etc.
- GitHub / portfolio: https://github.com/argus-66/

## Next Steps

1. Start Chrome with CDP enabled (see `scripts/launch_chrome.sh`).
2. Install and run Redis and Ollama as needed for discovery and LLM inference.
3. Start the backend (FastAPI) and frontend (Next.js) as outlined in the master spec.

Commands to launch Chrome for CDP (Linux):

```sh
# Make script executable once
chmod +x ./scripts/launch_chrome.sh

# Launch Chrome with CDP and your Profile 1
./scripts/launch_chrome.sh
```


See `backend/config.json` for the machine-readable copy of these values used by the backend.
