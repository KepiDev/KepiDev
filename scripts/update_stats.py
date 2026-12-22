"""Generate self-contained public GitHub telemetry SVGs. No third-party deps."""
import argparse
import datetime as dt
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parents[1]
BG, SURFACE, ACCENT, SECONDARY, TEXT = "#0D0D0D", "#171717", "#FFB000", "#B87818", "#E8E8E8"
MUTED = "#A6A29B"
API = "https://api.github.com"
QUERY = """
query($login:String!) {
  user(login:$login) {
    contributionsCollection {
      restrictedContributionsCount
      contributionCalendar { totalContributions weeks { contributionDays { date contributionCount } } }
    }
  }
}
"""

class DataError(Exception):
    pass

def request(path, token=None, body=None):
    if not path.startswith("/"):
        raise DataError("Invalid API path")
    data = json.dumps(body).encode() if body is not None else None
    headers = {"Accept":"application/vnd.github+json", "User-Agent":"KepiProfile/1.0", "X-GitHub-Api-Version":"2022-11-28"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = "Bearer " + token
    req = urllib.request.Request(API + path, data=data, headers=headers)
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.load(resp)

def integer(value):
    if type(value) is not int or value < 0:
        raise DataError("Unexpected count")
    return value

def date(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise DataError("Unexpected date")
    return dt.date.fromisoformat(value)

def public_repos(login, get=request):
    """Public unauthenticated REST only. Pagination stops on a short page."""
    login = urllib.parse.quote(login, safe="")
    total = stars = 0
    seen = set()
    for page in range(1, 101):
        repos = get(f"/users/{login}/repos?type=owner&per_page=100&page={page}&sort=full_name&direction=asc")
        if not isinstance(repos, list):
            raise DataError("Invalid repository list")
        for repo in repos:
            if repo.get("private") is not False or repo.get("owner",{}).get("login","").lower() != urllib.parse.unquote(login).lower():
                raise DataError("Nonpublic or unexpected repository")
            repo_id = integer(repo.get("id"))
            if repo_id in seen:
                raise DataError("Duplicate repo across pages")
            seen.add(repo_id)
            total += 1
            stars += integer(repo.get("stargazers_count"))
        if len(repos) < 100:
            return {"repos":total,"stars":stars}
    raise DataError("Repository pagination limit")

def public_calendar(login, token, get=request):
    if not token:
        raise DataError("Workflow token unavailable")
    result = get("/graphql", token, {"query": QUERY, "variables": {"login":login}})
    if not isinstance(result, dict) or result.get("errors"):
        raise DataError("GraphQL unavailable")
    collection = result["data"]["user"]["contributionsCollection"]
    # The calendar can aggregate private contribution counts when sharing is enabled.
    # This profile never displays that aggregate; fall back to documented public events.
    if integer(collection["restrictedContributionsCount"]) != 0:
        raise DataError("Calendar contains restricted contributions")
    cal = collection["contributionCalendar"]
    total, days = integer(cal["totalContributions"]), {}
    for week in cal["weeks"]:
        for day in week["contributionDays"]:
            key = date(day["date"]).isoformat()
            if key in days:
                raise DataError("Duplicate calendar day")
            days[key] = integer(day["contributionCount"])
    if not days or sum(days.values()) != total:
        raise DataError("Incomplete calendar")
    dates = sorted(map(date,days))
    if len(dates) > 370 or (dates[-1]-dates[0]).days+1 != len(dates):
        raise DataError("Calendar gaps")
    return {"source":"calendar","total":total,"days":days}

def public_events(login, today, get=request):
    """Fallback: observed *public events*, not contributions or commits.
    REST exposes at most the recent window and 300 events; this chart is deliberately labeled.
    """
    days, seen = {}, set()
    start = today-dt.timedelta(days=89)
    for page in range(1,4):
        result = get(f"/users/{urllib.parse.quote(login,safe='')}/events/public?per_page=100&page={page}")
        if not isinstance(result,list):
            raise DataError("Invalid event list")
        for event in result:
            if event.get("public") is not True:
                raise DataError("Nonpublic or unknown event visibility")
            key = event.get("id")
            if not isinstance(key,str) or key in seen:
                raise DataError("Invalid/duplicate event id")
            seen.add(key)
            day = date(event["created_at"][:10])
            if start <= day <= today:
                days[day.isoformat()] = days.get(day.isoformat(),0)+1
        if len(result)<100:
            break
    # A missing event on a day does not establish zero activity; render unknown cells.
    return {"source":"events","total":sum(days.values()),"days":days,"start":start.isoformat(),"end":today.isoformat()}

def blank():
    return {"schema":1,"repos":None,"activity":None}

def refresh(previous, login, token, today, get=request):
    out = blank()
    out.update(previous)
    check = today.isoformat()
    errors = []
    try:
        out["repos"] = {**public_repos(login,get),"verified":check}
    except Exception:
        errors.append("Public repository API unavailable; retained last verified data.")
    try:
        out["activity"] = {**public_calendar(login,token,get),"verified":check}
    except Exception:
        # Preserve annual calendar rather than replacing a known longer-range metric unless
        # public events are all that was previously available. It remains dated as last verified.
        if (previous.get("activity") or {}).get("source") == "calendar":
            errors.append("Public calendar unavailable; retained last verified calendar.")
        else:
            try:
                out["activity"] = {**public_events(login,today,get),"verified":check}
                errors.append("Public calendar unavailable; using public event stream instead.")
            except Exception:
                errors.append("Public activity unavailable; retained last verified data.")
    return out,errors

def txt(x,y,s,size=14,color=TEXT,weight=400,anchor="start"):
    return f'<text x="{x}" y="{y}" fill="{color}" font-family="ui-monospace, SFMono-Regular, Consolas, monospace" font-size="{size}" font-weight="{weight}" text-anchor="{anchor}">{escape(str(s))}</text>'

def rect(x,y,w,h,fill,stroke="none",r=4):
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{fill}" stroke="{stroke}"/>'

def svg(w,h,title,desc,content):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-labelledby="title description">\n'
            f'<title id="title">{escape(title)}</title><desc id="description">{escape(desc)}</desc>\n'
            f'{rect(0,0,w,h,BG,r=0)}{rect(1,1,w-2,h-2,BG,SURFACE,14)}\n'
            + "\n".join(content) + "\n</svg>\n")

def heading(w,m,title,sub):
    return [rect(m,25,5,21,ACCENT,r=1),txt(m+15,42,title,19,ACCENT,700),txt(w-m,42,sub,12,MUTED,400,"end")]

def stats_svg(state,mobile=False):
    w,h,m = (420,288,18) if mobile else (840,216,36)
    repos = state.get("repos") or {}
    activity = state.get("activity") or {}
    activity_label = ("PUBLIC EVENTS / 90D" if activity.get("source")=="events" else "CONTRIBUTIONS / YEAR")
    cards = [("PUBLIC REPOS",repos.get("repos")),("STARS RECEIVED",repos.get("stars")),(activity_label,activity.get("total"))]
    content=heading(w,m,"GITHUB / TELEMETRY","PUBLIC ONLY")
    if mobile:
        cw = w-2*m
        for i,(label,v) in enumerate(cards):
            y=59+i*62
            content += [rect(m,y,cw,53,SURFACE),txt(m+12,y+31,label,13,MUTED,600),txt(w-m-12,y+35,v if v is not None else "—",27,ACCENT,700,"end")]
        footer=261
    else:
        cw=(w-2*m-24)/3
        for i,(label,v) in enumerate(cards):
            x=m+i*(cw+12)
            content += [rect(x,66,cw,103,SURFACE),txt(x+14,90,label,13,MUTED,600),txt(x+14,144,v if v is not None else "—",40,ACCENT,700)]
        footer=195
    stamp=f'Repos: {repos.get("verified","UNMEASURED")}  |  Activity: {activity.get("verified","UNMEASURED")}'
    content += [txt(m,footer,stamp,11 if mobile else 13,MUTED)]
    desc = "; ".join(label+": "+str(v if v is not None else "unmeasured") for label,v in cards)+". "+stamp
    return svg(w,h,"Public GitHub metrics",desc,content)

def calendar_svg(state,mobile=False):
    w,h,m=(420,240,18) if mobile else (840,250,36)
    activity=state.get("activity") or {}
    source=activity.get("source")
    has=bool(source)
    mode="EVENT STREAM" if source=="events" else "CONTRIBUTION CALENDAR"
    content=heading(w,m,"ACTIVITY / GRID","PUBLIC ONLY")
    content.append(txt(m,66,mode,12,MUTED,600))
    if not has:
        content += [rect(m,84,w-2*m,105,SURFACE),txt(w/2,126,"UNMEASURED",20,ACCENT,700,"middle"),txt(w/2,151,"Awaiting first verified GitHub API sync",12,MUTED,400,"middle"),txt(m,218,"SOURCE: GITHUB API  |  NO DATA YET",11,MUTED)]
        return svg(w,h,"GitHub activity pending","No public activity data has been verified.",content)
    days=activity["days"]
    if source=="calendar":
        start,end=min(map(date,days)),max(map(date,days))
    else:
        start,end=date(activity["start"]),date(activity["end"])
    grid_start=start-dt.timedelta(days=(start.weekday()+1)%7)
    grid_end=end+dt.timedelta(days=(5-end.weekday())%7)
    cols=(grid_end-grid_start).days//7+1
    maxcols=26 if mobile else 54
    if cols>maxcols:
        grid_start=grid_end-dt.timedelta(days=maxcols*7-1)
        cols=maxcols
    step=min(22,(w-2*m-26)/max(cols,1))
    cell=min(step-2,16)
    y0=87
    x0=m+22
    def color(value):
        if value is None: return BG
        if value==0: return SURFACE
        if value==1: return "#64440D"
        if value<4: return SECONDARY
        if value<8:return "#D79416"
        return ACCENT
    for col in range(cols):
        for row in range(7):
            d=grid_start+dt.timedelta(days=col*7+row)
            k=d.isoformat()
            observed=days.get(k)
            x,y=x0+col*step,y0+row*14
            content.append(rect(round(x,2),y,round(cell,2),11,color(observed),SURFACE if observed is None else "none",2))
    content.append('<style>@keyframes kepiActivityScan{0%,100%{opacity:0;transform:translateX(0)}12%{opacity:.42}88%{opacity:.42}99%{transform:translateX('+str(round(cols*step-cell,2))+'px);opacity:0}}.kepiActivityScan{opacity:0;animation:kepiActivityScan 11s ease-in-out infinite}@media(prefers-reduced-motion:reduce){.kepiActivityScan{animation:none;opacity:0}}</style>')
    content.append(f'<rect class="kepiActivityScan" x="{x0}" y="{y0}" width="{round(cell,2)}" height="95" rx="2" fill="{ACCENT}" opacity="0"/>')
    for row,lab in [(1,"M"),(3,"W"),(5,"F")]:
        content.append(txt(m,y0+row*14+10,lab,9,MUTED))
    period=f"{max(start,grid_start).isoformat()} — {end.isoformat()}"
    content += [txt(m,200,period,12,MUTED),txt(w-m,200,f"TOTAL: {activity['total']}",13,ACCENT,700,"end")]
    foot=("Public API events • observed only; feed capped" if source=="events" else "Calendar contributions • public-only")
    content += [txt(m,220,foot,11,MUTED),txt(m,235,"Last verified: "+activity["verified"],11,MUTED)]
    return svg(w,h,"Public GitHub activity grid",f"{mode}. {period}. Verified {activity['verified']}. Total {activity['total']}. {foot}.",content)

def write(path,content):
    path.parent.mkdir(parents=True,exist_ok=True)
    data=content.encode("utf-8")
    if path.exists() and path.read_bytes()==data:
        return
    temp=path.with_name(path.name+".tmp")
    temp.write_bytes(data)
    temp.replace(path)

def render(root,state):
    write(root/"assets/stats.svg",stats_svg(state))
    write(root/"assets/stats-mobile.svg",stats_svg(state,True))
    write(root/"assets/activity.svg",calendar_svg(state))
    write(root/"assets/activity-mobile.svg",calendar_svg(state,True))

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--render-only",action="store_true")
    args=parser.parse_args()
    state_path=ROOT/"assets/github-stats.json"
    previous=json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else blank()
    if args.render_only:
        state=previous
    else:
        login=os.environ.get("PROFILE_LOGIN","")
        if not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})",login):
            parser.error("PROFILE_LOGIN must be a GitHub login")
        state,errors=refresh(previous,login,os.environ.get("GITHUB_TOKEN"),dt.datetime.now(dt.timezone.utc).date())
        for err in errors:
            print("::warning::"+err)
    write(state_path,json.dumps(state,indent=2,sort_keys=True,ensure_ascii=True)+"\n")
    render(ROOT,state)
    if not args.render_only:
        print("Public metric assets generated.")

if __name__=="__main__":
    main()

