import requests,re
S=requests.Session(); S.headers["User-Agent"]="Mozilla/5.0"
h=S.get("https://www.allencounty.in.gov/186/Property-Record-Card-Search",timeout=40).text
for m in re.findall(r'<(?:form|iframe|a)[^>]+(?:action|src|href)="([^"]+)"',h):
    if re.search(r'prop|record|card|comps|parcel|search|gis|assess',m,re.I): print("LINK",m)
i=h.find("Property Record Card"); print(re.sub(r'\s+',' ',h[i:i+4000]))
