import hashlib, json, os, re, subprocess, tempfile
from pathlib import Path

NAMES = {
    "com.marea.marea": "Marea",
    "cat.elpoble.joc": "El Poble",
    "com.alsol.cronica_dels_regnes": "Crònica dels Regnes",
    "com.escacscatalans.escacs_catalans": "Escacs Catalans",
    "com.riskgame.risk_working": "Riisk",
    "com.riskgame.risk_narrative": "Riisk Narratiu"
}

QUERY = """query($after:String){
 user(login:"alsolanes"){
  repositories(first:40,after:$after,privacy:PUBLIC,ownerAffiliations:OWNER){
   pageInfo{endCursor hasNextPage}
   nodes{name isFork isArchived description repositoryTopics(first:20){nodes{topic{name}}}
    releases(first:8,orderBy:{field:CREATED_AT,direction:DESC}){
     nodes{tagName publishedAt isDraft isPrerelease
      releaseAssets(first:50){nodes{name digest downloadUrl size}}}}}
  }
 }
}"""
SDK = Path(os.environ.get("ANDROID_HOME","C:/Android"))/"build-tools"/"35.0.0"
def run(*args):
    return subprocess.check_output(args,encoding="utf-8",errors="replace")

def repositories():
    cursor=[]
    while True:
        page=json.loads(run("gh","api","graphql","-f","query="+QUERY,*cursor))["data"]["user"]["repositories"]
        yield from page["nodes"]
        if not page["pageInfo"]["hasNextPage"]: break
        cursor=["-f","after="+page["pageInfo"]["endCursor"]]

def inspect(path):
    badging=run(str(SDK/("aapt.exe" if os.name=="nt" else "aapt")),"dump","badging",str(path))
    if "application-debuggable" in badging: return None
    certs=run("java","-jar",str(SDK/"lib/apksigner.jar"),"verify","--print-certs",str(path))
    cert,=re.findall(r"Signer #\d+ certificate SHA-256 digest: ([a-f0-9]{64})",certs)
    pkg,code,v=re.search(r"package: name='([^']+)' versionCode='(\d+)' versionName='([^']+)'",badging).groups()
    label=re.search(r"application-label(?:-ca)?:'(.+)'",badging)
    return dict(pkg=pkg,code=int(code),v=v,cert=cert,name=label[1] if label else pkg)

def generate():
    target=Path("catalog.json")
    old=json.loads(target.read_text("utf8")) if target.exists() else []
    previous={a["pkg"]:a for a in old}
    found={}
    for repo in repositories():
        topics={t["topic"]["name"] for t in repo["repositoryTopics"]["nodes"]}
        if repo["isFork"] or repo["isArchived"] or "aparador-ignore" in topics: continue
        name=repo["name"]
        for release in sorted(repo["releases"]["nodes"],key=lambda r:r["publishedAt"] or "",reverse=True):
            if release["isDraft"] or not release["publishedAt"]: continue
            files=[f for f in release["releaseAssets"]["nodes"] if f["name"].lower().endswith(".apk")]
            if not files: continue
            files.sort(key=lambda f:(bool(re.search("arm64|armeabi|x86",f["name"],re.I)),-f["size"]))
            for f in files:
                if len(files)>1 and re.search("arm64|armeabi|x86",f["name"],re.I) and f!=files[0]: continue
                url=f["downloadUrl"]
                digest=f["digest"] or ""
                if not url.startswith("https://github.com/alsolanes/"+name+"/releases/download/") or not re.fullmatch("sha256:[a-f0-9]{64}",digest):
                    raise ValueError("Invalid asset "+name)
                cached=next((x for x in old if x.get("distribution") is True and x["hash"]==digest[7:] and x["repo"]==name),None)
                if cached:
                    a=cached.copy()
                else:
                    with tempfile.TemporaryDirectory() as d:
                        path=Path(d)/"app.apk"
                        run("curl","--proto","=https","-fsSL","--retry","3","-o",str(path),url)
                        with path.open("rb") as stream:
                            if hashlib.file_digest(stream,"sha256").hexdigest()!=digest[7:]: raise ValueError(name)
                        a=inspect(path)
                if a is None:
                    print("::warning::Omitted debug build in "+name)
                    for key,value in previous.items():
                        if value.get("distribution") is True and value["repo"]==name: found.setdefault(key,value)
                    continue
                pkg=a["pkg"]
                a["name"]=NAMES.get(pkg,a["name"])
                prior=previous.get(pkg)
                if prior and (prior["cert"]!=a["cert"] or prior["repo"]!=name or prior["code"]>a["code"]):
                    print("::warning::Review signature, source or version of "+name)
                    if prior.get("distribution") is True: found[pkg]=prior
                    continue
                if pkg in found: continue
                notes=json.loads(run("gh","api","repos/alsolanes/"+name+"/releases/tags/"+release["tagName"]))["body"] or ""
                # Keep the identities of verified releases superseded without a versionCode bump.
                if prior and prior.get("distribution") and prior["code"] == a["code"]:
                    replaced = [prior["hash"], *prior.get("replaces", [])]
                    a["replaces"] = list(dict.fromkeys(h for h in replaced if h != digest[7:]))[:32]
                a.update(distribution=True,repo=name,url=url,hash=digest[7:],size=f["size"],date=release["publishedAt"],
                         beta=release["isPrerelease"],notes=notes[:5000],desc=repo["description"] or "",
                         type="Jocs" if pkg in {"cat.basquet.diumenge.prova","cat.sundayleague.hero.seasonqa","cat.sobirania.estrategia"} or topics & {"joc","game","games","jocs"} else "Eines")
                found[pkg]=a
                print(name,pkg,a["code"])
            break
    if not found: raise ValueError("Empty catalog")
    target.write_text(json.dumps([found[k] for k in sorted(found)],ensure_ascii=False,indent=2)+"\n","utf8")

if __name__=="__main__": generate()

