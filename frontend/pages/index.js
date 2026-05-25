import {useState} from 'react'

export default function Home(){
  const [file, setFile] = useState(null)
  const [resp, setResp] = useState(null)
  const upload = async (e) =>{
    e.preventDefault()
    if(!file) return
    const fd = new FormData()
    fd.append('file', file)
    const r = await fetch('http://127.0.0.1:8000/api/resume/upload', {method:'POST', body: fd})
    const j = await r.json()
    setResp(j)
  }
  return (
    <main style={{padding:20,fontFamily:'sans-serif'}}>
      <h1>AutoApply — Upload Resume</h1>
      <form onSubmit={upload}>
        <input type="file" onChange={e=>setFile(e.target.files[0])} />
        <button type="submit">Upload</button>
      </form>
      {resp && (
        <pre style={{whiteSpace:'pre-wrap',marginTop:20}}>{JSON.stringify(resp,null,2)}</pre>
      )}
    </main>
  )
}
