"""Check generated links, publisher separation and catalog coverage before deployment."""
import argparse,concurrent.futures,gzip,json,re
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin,urlsplit,unquote,parse_qs
SHOP_HOST='urbanclothesmarket.myspreadshop.com'
class Links(HTMLParser):
 def __init__(self):super().__init__();self.anchors=[];self.base='';self.title=False;self.h1=0
 def handle_starttag(self,t,attrs):
  a=dict(attrs)
  if t=='base':self.base=a.get('href','')
  if t=='title':self.title=True
  if t=='h1':self.h1+=1
  if t=='a' and a.get('href'):self.anchors.append(a['href'])
def _parse_file(args):
 root,f,domain=args
 page=f.relative_to(root).as_posix()
 if re.fullmatch(r'google[a-z0-9]+\.html',page,re.I):return None
 p=Links();p.feed(f.read_text(encoding='utf-8'));base=urljoin('https://'+domain+'/'+page,p.base)
 local_dests=[];book_urls=[];merch_urls=[];shop_urls=[];unexpected=[]
 for a in p.anchors:
  url=urljoin(base,a);u=urlsplit(url)
  if u.scheme in ('mailto','tel'):continue
  if u.netloc==domain:
   dest=unquote(u.path).lstrip('/');dest+='index.html' if not dest or dest.endswith('/') else ''
   local_dests.append(dest)
  elif u.netloc=='www.amazon.com' and u.path.startswith('/dp/'):book_urls.append(url)
  elif u.netloc=='www.spreadshirt.com':merch_urls.append(url)
  elif u.netloc==SHOP_HOST:shop_urls.append(url)
  elif u.netloc in ['www.youtube.com','youtube.com','www.amazon.com','service.spreadshirt.com','help.spreadshirt.com','urbanclothesmarket.com','jasontvmarketplace.com']:pass
  else:unexpected.append(url)
 return page,p.title,local_dests,book_urls,merch_urls,shop_urls,unexpected
def run(folder,src,domain):
 root=Path(folder);src=Path(src);products={v['url'] for g in json.loads(gzip.decompress((src/'merch.json.gz').read_bytes())) for v in g['items']}
 books={'https://www.amazon.com/dp/'+f['asin'] for b in json.loads((src/'books.json').read_text()) for f in b['formats']};archive=json.loads(gzip.decompress((src/'archive.json.gz').read_bytes()))
 seen=set();issues=[];localcache={};market=set();n=0
 shop_file=src/'spreadshop-designs.json';shop_designs={}
 if shop_file.is_file():shop_designs={(d['id'],d['sellable'],d['appearance']) for d in json.loads(shop_file.read_text())['designs']}
 shop_seen=set()
 def shop_ok(url):
  u=urlsplit(url)
  if u.path in ['','/','/imprint'] and not u.query:return True
  q=parse_qs(u.query);key=(u.path.rsplit('-A',1)[-1],q.get('sellable',[''])[0],q.get('appearance',[''])[0])
  if key in shop_designs:shop_seen.add(key);return True
  return False
 html_files=list(root.rglob('*.html'))
 with concurrent.futures.ThreadPoolExecutor(16) as pool:
  for item in pool.map(_parse_file,[(root,f,domain) for f in html_files],chunksize=64):
   if item is None:n+=1;continue
   page,has_title,local_dests,book_urls,merch_urls,shop_urls,unexpected=item;n+=1
   if not has_title:issues.append((page,'missing title'))
   for dest in local_dests:
    if dest not in localcache:localcache[dest]=(root/dest).is_file()
    if not localcache[dest]:issues.append((page,'missing local '+dest))
   for url in book_urls:
    if url not in books:issues.append((page,'unknown book '+url))
    seen.add(url)
   for url in merch_urls:
    if url not in products:issues.append((page,'unknown seller offer '+url))
    market.add(url)
   for url in shop_urls:
    if not shop_ok(url):issues.append((page,'unknown Spreadshop link '+url))
   for url in unexpected:issues.append((page,'unexpected destination '+url))
 if market!=products:issues.append(('catalog',f'{len(products-market)} merchandise offers absent from HTML'))
 if shop_seen!=shop_designs:issues.append(('catalog',f'{len(shop_designs-shop_seen)} Spreadshop designs absent from HTML'))
 if seen!=books:issues.append(('catalog',f'{len(books-seen)} Amazon editions absent from HTML'))
 for v in archive:
  if not (root/'watch'/v['id']/'index.html').is_file():issues.append(('archive','missing '+v['id']))
 print('HTML pages',n,'checked internal destinations',len(localcache),'seller offers',len(market),'Amazon editions',len(seen),'YouTube uploads',len(archive),'Spreadshop designs',len(shop_seen),'errors',len(issues),flush=True)
 if issues:print(issues[:15]);raise SystemExit(1)
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--out',required=True);p.add_argument('--source',default=str(Path(__file__).resolve().parent));p.add_argument('--domain',required=True);a=p.parse_args();run(a.out,a.source,a.domain)
