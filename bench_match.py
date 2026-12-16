import pandas as pd, re, glob
R='/home/claude/existing-solar-detection/data/bench/'
b=pd.concat([pd.read_csv(f,dtype={'zip':str}) for f in glob.glob(R+'*.gz')],ignore_index=True)
b['yr']=pd.to_numeric(b.year.astype(str).str.extract(r'(\d{4})')[0],errors='coerce')
AB={'STREET':'ST','AVENUE':'AVE','ROAD':'RD','BOULEVARD':'BLVD','DRIVE':'DR','PLACE':'PL','EAST':'E','WEST':'W','NORTH':'N','SOUTH':'S','LANE':'LN','PARKWAY':'PKWY','COURT':'CT','TERRACE':'TER','NORTHWEST':'NW','NORTHEAST':'NE','SOUTHWEST':'SW','SOUTHEAST':'SE','HIGHWAY':'HWY','PIKE':'PIKE','SAINT':'ST'}
def key(a,z):
    if not isinstance(a,str): return None
    a=a.upper().split(',')[0]
    a=re.sub(r'[^A-Z0-9 \-]',' ',a)
    t=[AB.get(x,x) for x in a.split()]
    t=[re.sub(r'^(\d+)(ST|ND|RD|TH)$',r'\1',x) for x in t]
    if not t or not re.match(r'^\d',t[0]): return None
    lo=t[0].split('-')[0]
    rest=[x for x in t[1:] if x not in ('N','S','E','W','NE','NW','SE','SW','ST','AVE','RD','BLVD','DR','PL','LN','PKWY','CT','HWY','STE','SUITE','FL','FLOOR','UNIT') and not re.match(r'^\d+$',x) or re.match(r'^\d+$',x)]
    street=next((x for x in t[1:] if x not in ('N','S','E','W','NE','NW','SE','SW')),'')
    return (lo,street,str(z)[:5])
b['k']=[key(a,z) for a,z in zip(b.address,b.zip)]
b=b[b.k.notna()]
d=pd.read_csv('/home/claude/bright_spot_data_processing/data/clean/dashboard_data_draft.csv',low_memory=False,dtype={'Site_Postal_Code':str})
d=d[d.Site_State_Abbreviation.isin(['DC','MD','NY'])]
d['k']=[key(a,z) for a,z in zip(d.Site_Address,d.Site_Postal_Code)]
bk=b.sort_values('yr').groupby('k').tail(1).set_index('k')
m=d[d.k.isin(bk.index)].copy()
for c in ['name','address','gfa','elec_kwh','property_type','yr','source']: m['b_'+c]=m.k.map(bk[c])
m=m[m.b_gfa>=1000]
cols=['BPHC_Assigned_Number','Health_Center_Name','Site_Name','Site_Address','Site_State_Abbreviation','b_name','b_address','b_property_type','b_yr','b_gfa','floor_area_sqft_est','est_floors','tall_building','building_height_m','b_elec_kwh','annual_energy_consumption_kwh','intensity_kwh_per_sqft','b_source']
cols=[c for c in cols if c in m.columns]
m[cols].to_csv('matches.csv',index=False)
print(len(m), m.b_source.value_counts().to_dict())
