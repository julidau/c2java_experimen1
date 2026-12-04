/* cc2ast.c - compact C11(+GNU) parser emitting a JSON AST. Each node's optional "w" array holds the
   trivia (whitespace+comments) preceding each fixed token the node owns, so ast2c can reproduce the
   source byte for byte.  Usage: cc2ast [file] > ast.json */
#define _GNU_SOURCE
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <ctype.h>
#define S(a,b) !strcmp(a,b)
enum{ID,NUM,CHR,STR,PU,DIR,END};
typedef struct{char*s,*w;int k;}K;K*tk;int nt,p,nsy;
typedef struct V{char*key,*s;int t;struct V*c,*n,**e;}V;     /* JSON value: 'S'tring 'O'bject 'A'rray 'B'ool */
struct{char*s;int t;}sy[1<<16];                               /* typedef/shadowing scope stack */
char*QUAL="typedef extern static auto register _Thread_local __thread const volatile restrict __restrict "
 "__restrict__ __const __volatile __volatile__ inline __inline __inline__ _Noreturn __extension__ _Atomic",
 *TYP="void char short int long float double signed __signed __signed__ unsigned _Bool _Complex __complex__ "
 "__int128 __builtin_va_list _Float16 _Float32 _Float64 _Float128 _Float32x _Float64x __float128 __fp16 __bf16 __auto_type",
 *TOF="typeof __typeof__ __typeof _Atomic _Alignas",*ATTR="__attribute__ __attribute __declspec",*ASM="__asm__ __asm asm",
 *P3[]={"<<=",">>=","...","->","++","--","<<",">>","<=",">=","==","!=","&&","||","*=","/=","%=","+=","-=","&=","^=","|=","##",0};
int in(char*l,char*s){int n=strlen(s);for(char*q=l;(q=strstr(q,s));q++)if((q==l||q[-1]==' ')&&(q[n]==' '||!q[n]))return 1;return 0;}
void die(char*m){int l=1;for(int i=0;i<=p&&i<nt;i++)for(char*s=tk[i].w;*s;)l+=*s++=='\n';
  fprintf(stderr,"line %d: %s near '%s'\n",l,m,tk[p].s);exit(1);}
V*nv(int t,char*s){V*v=calloc(1,sizeof*v);v->t=t;v->s=s;v->e=&v->c;return v;}
V*push(V*a,V*v){if(v)*a->e=v,a->e=&v->n;return a;}
V*set(V*o,char*k,V*v){if(v)v->key=k,push(o,v);return o;}
V*get(V*o,char*k){for(V*c=o?o->c:0;c;c=c->n)if(S(c->key,k))return c;return 0;}
V*ne(V*a){return a->c?a:0;}
V*str(char*s){return nv('S',s);}
V*N(char*k){V*o=nv('O',0);set(o,"k",str(k));return set(o,"w",nv('A',0));}
int is2(int i,char*s){return tk[i].k!=STR&&tk[i].k!=CHR&&S(tk[i].s,s);}
int is(char*s){return is2(p,s);}
int kw(int i,char*l){return tk[i].k==ID&&in(l,tk[i].s);}
char*ex(V*n,char*s){if(tk[p].k==END||s&&!is(s))die(s?s:"token expected");push(get(n,"w"),str(tk[p].w));return tk[p++].s;}
V*leaf(char*k){V*n=N(k);return set(n,"v",str(ex(n,0)));}
int istd(char*s){for(int i=nsy;i--;)if(S(sy[i].s,s))return sy[i].t;return 0;}
int istype(int i){return kw(i,QUAL)&&!kw(i,"__extension__")||kw(i,TYP)||kw(i,TOF)||kw(i,ATTR)||kw(i,"struct union enum")||tk[i].k==ID&&istd(tk[i].s);}
int declstart(int i){while(kw(i,"__extension__"))i++;return istype(i)||kw(i,"_Static_assert");}
void lex(char*p){int bol=1;
  for(;;){char*s=p;K*t;
    for(;;)if(*p=='\n')bol=1,p++;else if(isspace(*p))p++;else if(*p=='\\'&&p[1]=='\n')p+=2;
      else if(*p=='/'&&p[1]=='*'){char*q=strstr(p+2,"*/");p=q?q+2:p+strlen(p);}
      else if(*p=='/'&&p[1]=='/'||bol&&*p=='#'&&(isdigit(p[1+strspn(p+1," \t")])||!strncmp(p+1+strspn(p+1," \t"),"line",4)))
        while(*p&&*p!='\n')p++;                              /* line markers are trivia */
      else break;
    if(!(nt&1023))tk=realloc(tk,(nt+1024)*sizeof*tk);
    t=tk+nt++;t->w=strndup(s,p-s);s=p;t->k=PU;
    if(!*p){t->k=END;t->s="";return;}
    if(*p=='#'&&bol)for(t->k=DIR;*p&&*p!='\n';)p++;
    else if(isdigit(*p)||*p=='.'&&isdigit(p[1]))for(t->k=NUM;isalnum(*p)||*p=='_'||*p=='.'||strchr("+-",*p)&&strchr("eEpP",p[-1]);)p++;
    else if(isalpha(*p)||*p=='_'){for(t->k=ID;isalnum(*p)||*p=='_';)p++;
      if((*p=='"'||*p=='\'')&&(p-s==1&&strchr("LuU",*s)||p-s==2&&*s=='u'&&s[1]=='8'))goto q;}
    else if(*p=='"'||*p=='\''){q:t->k=*p=='"'?STR:CHR;for(char c=*p++;*p&&*p!=c;)p+=*p=='\\'&&p[1]?2:1;if(*p)p++;}
    else{int i=0;for(;P3[i]&&strncmp(p,P3[i],strlen(P3[i]));i++);p+=P3[i]?strlen(P3[i]):1;}
    t->s=strndup(s,p-s);bol=0;}}
V*expr(),*assign(),*cond(),*un(),*init(),*block(),*decl(int),*item(int),*spec(),*dcl(),*tyname(),*stmt();
V*opaque(char*k){V*n=N(k);char*b;size_t z;FILE*m=open_memstream(&b,&z);int d=0;fputs(ex(n,0),m);
  while(kw(p,"volatile __volatile__ __volatile goto inline __inline"))fprintf(m,"%s%s",tk[p].w,tk[p].s),p++;
  if(is("("))do d+=is("(")-is(")"),fprintf(m,"%s%s",tk[p].w,tk[p].s);while(tk[++p].k!=END&&d);
  fclose(m);return set(n,"v",str(b));}
V*attrs(){V*a=nv('A',0);while(kw(p,ATTR)||kw(p,ASM))push(a,opaque("attr"));return ne(a);}
/* ---- expressions ---- */
V*prim(){V*n,*a;
  if(kw(p,"_Generic")){n=N("generic");ex(n,0);ex(n,"(");set(n,"e",assign());a=nv('A',0);
    while(is(",")){V*g=N("assoc");ex(n,",");if(is("default"))ex(g,0);else set(g,"type",tyname());
      ex(g,":");push(a,set(g,"e",assign()));}
    ex(n,")");return set(n,"assoc",a);}
  if(tk[p].k==ID)return leaf("id");if(tk[p].k==NUM)return leaf("num");if(tk[p].k==CHR)return leaf("chr");
  if(tk[p].k==STR){n=N("str");a=nv('A',0);while(tk[p].k==STR)push(a,str(ex(n,0)));return set(n,"v",a);}
  if(is("(")&&is2(p+1,"{")){n=N("stmtexpr");ex(n,"(");set(n,"body",block());ex(n,")");return n;}
  if(is("(")){n=N("paren");ex(n,"(");set(n,"e",expr());ex(n,")");return n;}
  die("expression expected");return 0;}
V*post(V*e){V*n,*a;
  for(;;e=n)
    if(is("[")){n=N("index");set(n,"e",e);ex(n,"[");set(n,"i",expr());ex(n,"]");}
    else if(is("(")){n=N("call");set(n,"f",e);ex(n,"(");a=nv('A',0);
      while(!is(")")){push(a,istype(p)?tyname():assign());if(!is(","))break;ex(n,",");}
      ex(n,")");set(n,"args",ne(a));}
    else if(is(".")||is("->")){n=N("member");set(n,"op",str(tk[p].s));set(n,"e",e);ex(n,0);set(n,"m",str(ex(n,0)));}
    else if(is("++")||is("--")){n=N("post");set(n,"op",str(tk[p].s));set(n,"e",e);ex(n,0);}
    else return e;}
V*un(){V*n;char*s=tk[p].s;
  if(tk[p].k==PU&&in("++ -- & * + - ~ ! &&",s)||kw(p,"__extension__ __real__ __imag__")){
    n=N("unary");set(n,"op",str(s));ex(n,0);return set(n,"e",un());}
  if(kw(p,"sizeof _Alignof __alignof__ __alignof alignof")){n=N("sizeof");set(n,"op",str(s));ex(n,0);
    if(!is("(")||!istype(p+1))return set(n,"e",un());
    ex(n,"(");set(n,"type",tyname());ex(n,")");return n;}
  if(is("(")&&istype(p+1)){n=N("cast");ex(n,"(");set(n,"type",tyname());ex(n,")");
    if(!is("{"))return set(n,"e",un());
    n->c->s="compound";return post(set(n,"init",init()));}
  return post(prim());}
int prec(){char*b[]={"||","&&","|","^","&","== !=","< > <= >=","<< >>","+ -","* / %",0};
  for(int i=0;b[i]&&tk[p].k==PU;i++)if(in(b[i],tk[p].s))return i+1;return 0;}
V*bin(int m){V*l=un(),*n;int q;
  while((q=prec())>m){n=N("bin");set(n,"op",str(tk[p].s));set(n,"l",l);ex(n,0);set(n,"r",bin(q));l=n;}return l;}
V*cond(){V*c=bin(0),*n;if(!is("?"))return c;n=N("cond");set(n,"c",c);ex(n,"?");
  if(!is(":"))set(n,"t",expr());ex(n,":");return set(n,"f",cond());}
V*assign(){V*c=cond(),*n;if(tk[p].k!=PU||!in("= *= /= %= += -= <<= >>= &= ^= |=",tk[p].s))return c;
  n=N("assign");set(n,"op",str(tk[p].s));set(n,"l",c);ex(n,0);return set(n,"r",assign());}
V*expr(){V*a=assign(),*n;while(is(",")){n=N("comma");set(n,"l",a);ex(n,",");set(n,"r",assign());a=n;}return a;}
V*initl(){V*n=N("initlist"),*a=nv('A',0),*it,*ds,*d;ex(n,"{");
  while(!is("}")){it=N("item");ds=nv('A',0);
    for(;;push(ds,d))if(is(".")){d=N("dfield");ex(d,0);set(d,"m",str(ex(d,0)));}
      else if(is("[")){d=N("didx");ex(d,0);set(d,"e",cond());if(is("...")){ex(d,0);set(d,"hi",cond());}ex(d,"]");}
      else break;
    set(it,"des",ne(ds));if(ds->c)ex(it,"=");push(a,set(it,"v",init()));
    if(!is(","))break;ex(n,",");if(is("}"))set(n,"trail",nv('B',0));}
  ex(n,"}");return set(n,"items",ne(a));}
V*init(){return is("{")?initl():assign();}
/* ---- declarations ---- */
V*sou(){V*n=N("struct"),*f;set(n,"tag",str(ex(n,0)));set(n,"attrs",attrs());
  if(tk[p].k==ID)set(n,"name",str(ex(n,0)));
  if(is("{")){ex(n,"{");for(f=nv('A',0);!is("}");)push(f,decl(2));ex(n,"}");set(n,"fields",f);}
  return n;}
V*enu(){V*n=N("enum"),*a,*e;ex(n,"enum");set(n,"attrs",attrs());if(tk[p].k==ID)set(n,"name",str(ex(n,0)));
  if(!is("{"))return n;
  for(ex(n,"{"),a=nv('A',0);!is("}");){e=N("enumerator");set(e,"name",str(ex(e,0)));set(e,"attrs",attrs());
    if(is("=")){ex(e,"=");set(e,"v",cond());}push(a,e);
    if(!is(","))break;ex(n,",");if(is("}"))set(n,"trail",nv('B',0));}
  ex(n,"}");return set(n,"items",a);}
V*spec(){V*a=nv('A',0),*n;int seen=0;char*s;
  for(;;push(a,n)){s=tk[p].s;
    if(kw(p,TOF)&&(!S(s,"_Atomic")||is2(p+1,"("))){n=N("typeof");set(n,"op",str(ex(n,0)));ex(n,"(");
      if(istype(p))set(n,"type",tyname());else set(n,"e",expr());ex(n,")");seen=1;}
    else if(kw(p,ATTR))n=opaque("attr");
    else if(kw(p,QUAL)||kw(p,TYP))n=leaf("kw"),seen|=!in(QUAL,s);
    else if(kw(p,"struct union"))n=sou(),seen=1;
    else if(kw(p,"enum"))n=enu(),seen=1;
    else if(tk[p].k==ID&&!seen&&istd(s))n=leaf("tname"),seen=1;
    else return a;}}
V*dcl(){V*n,*s,*a;
  if(is("*")){n=N("ptr");ex(n,0);a=nv('A',0);
    for(;;)if(kw(p,ATTR))push(a,opaque("attr"));else if(kw(p,QUAL))push(a,leaf("kw"));else break;
    set(n,"q",ne(a));return set(n,"d",dcl());}
  if(is("(")&&(is2(p+1,"*")||is2(p+1,"(")||is2(p+1,"[")||kw(p+1,ATTR)||tk[p+1].k==ID&&!istype(p+1)))
    {n=N("pd");ex(n,"(");set(n,"d",dcl());ex(n,")");}
  else n=tk[p].k==ID&&!kw(p,ATTR)&&!kw(p,ASM)?leaf("name"):0;
  for(;;n=s)
    if(is("[")){s=N("arr");set(s,"d",n);ex(s,"[");a=nv('A',0);while(kw(p,QUAL)||kw(p,"static"))push(a,leaf("kw"));
      set(s,"q",ne(a));if(!is("]"))set(s,"n",assign());ex(s,"]");}
    else if(is("(")){s=N("fn");set(s,"d",n);ex(s,"(");a=nv('A',0);
      while(!is(")")){V*m;if(is("...")){ex(s,0);set(s,"va",nv('B',0));break;}
        m=N("param");set(m,"spec",ne(spec()));set(m,"d",dcl());push(a,set(m,"attrs",attrs()));
        if(!is(","))break;ex(s,",");}
      ex(s,")");set(s,"params",ne(a));}
    else return n;}
V*tyname(){V*n=N("typename");set(n,"spec",ne(spec()));return set(n,"d",dcl());}
char*dname(V*d){while(d&&!S(d->c->s,"name"))d=get(d,"d");return d?get(d,"v")->s:0;}
V*decl(int m){V*n,*sp,*a,*d,*at,*e;int td=0;char*nm;
  if(kw(p,"_Static_assert")){n=N("sassert");ex(n,0);ex(n,"(");set(n,"e",cond());
    if(is(",")){ex(n,",");set(n,"msg",prim());}ex(n,")");ex(n,";");return n;}
  for(V*c=(sp=spec())->c;c;c=c->n)td|=S(c->c->s,"kw")&&S(get(c,"v")->s,"typedef");
  if(is(";")){n=N("decl");set(n,"spec",ne(sp));ex(n,";");return n;}
  d=dcl();at=attrs();
  if(!m&&(is("{")||declstart(p))){n=N("func");set(n,"spec",ne(sp));set(n,"d",d);set(n,"attrs",at);
    for(a=nv('A',0);!is("{");)push(a,decl(1));set(n,"kr",ne(a));return set(n,"body",block());}
  n=N("decl");set(n,"spec",ne(sp));
  for(a=nv('A',0);;d=dcl(),at=attrs()){e=N("init");set(e,"d",d);set(e,"attrs",at);
    if(m==2&&is(":")){ex(e,":");set(e,"bits",cond());}
    if(is("=")){ex(e,"=");set(e,"v",init());}
    if(m<2&&(nm=dname(d))&&(td||istd(nm)))sy[nsy].s=nm,sy[nsy++].t=td;
    push(a,e);if(!is(","))break;ex(n,",");}
  set(n,"items",a);ex(n,";");return n;}
/* ---- statements ---- */
V*block(){V*n=N("block"),*a=nv('A',0);int sv=nsy;ex(n,"{");while(!is("}"))push(a,item(1));nsy=sv;
  ex(n,"}");return set(n,"items",ne(a));}
V*sub(){return is("}")?0:item(1);}
V*exprstmt(){V*n=N(is(";")?"empty":"expr");if(!is(";"))set(n,"e",expr());ex(n,";");return n;}
V*item(int m){V*n;
  if(tk[p].k==DIR)return leaf("dir");
  if(tk[p].k==ID&&is2(p+1,":")&&!kw(p,"default")){n=N("label");set(n,"name",str(ex(n,0)));ex(n,":");return set(n,"s",sub());}
  return declstart(p)?decl(m):stmt();}
V*stmt(){V*n;char*s=tk[p].s;int sv=nsy;
  if(is("{"))return block();
  if(kw(p,ASM)){n=opaque("asm");ex(n,";");return n;}
  if(kw(p,"if")){n=N(s);ex(n,0);ex(n,"(");set(n,"c",expr());ex(n,")");set(n,"t",stmt());
    if(is("else")){ex(n,0);set(n,"e",stmt());}return n;}
  if(kw(p,"while switch")){n=N(s);ex(n,0);ex(n,"(");set(n,"c",expr());ex(n,")");return set(n,"body",stmt());}
  if(kw(p,"do")){n=N(s);ex(n,0);set(n,"body",stmt());ex(n,"while");ex(n,"(");set(n,"c",expr());
    ex(n,")");ex(n,";");return n;}
  if(kw(p,"for")){n=N(s);ex(n,0);ex(n,"(");set(n,"init",declstart(p)?decl(1):exprstmt());
    if(!is(";"))set(n,"c",expr());ex(n,";");if(!is(")"))set(n,"step",expr());ex(n,")");
    set(n,"body",stmt());nsy=sv;return n;}
  if(kw(p,"case")){n=N(s);ex(n,0);set(n,"e",cond());if(is("...")){ex(n,0);set(n,"hi",cond());}
    ex(n,":");return set(n,"s",sub());}
  if(kw(p,"default")){n=N(s);ex(n,0);ex(n,":");return set(n,"s",sub());}
  if(kw(p,"goto return")){n=N(s);ex(n,0);if(!is(";"))set(n,"e",expr());ex(n,";");return n;}
  if(kw(p,"break continue")){n=N(s);ex(n,0);ex(n,";");return n;}
  return exprstmt();}
/* ---- JSON out ---- */
void J(V*v){
  if(v->t=='S'){putchar('"');for(unsigned char*s=(unsigned char*)v->s;*s;s++)
      if(*s=='"'||*s=='\\')printf("\\%c",*s);else if(*s=='\n')printf("\\n");else if(*s<32)printf("\\u%04x",*s);else putchar(*s);
    putchar('"');return;}
  if(v->t=='B'){printf("true");return;}
  int o=v->t=='O',f=0;putchar(o?'{':'[');
  for(int w=0;w<1+o;w++)for(V*c=v->c;c;c=c->n){int e=1;
    if(o&&(c->key[0]=='w'&&!c->key[1])!=w)continue;
    if(o&&w){for(V*x=c->c;x;x=x->n)e&=!*x->s;if(e)continue;}
    if(f++)putchar(',');if(o)printf("\"%s\":",c->key);J(c);}
  putchar(o?'}':']');if(o&&S(v->c->s,"unit"))putchar('\n');}
int main(int c,char**v){char*b;size_t n;FILE*f=c>1?fopen(v[1],"r"):stdin,*m=open_memstream(&b,&n);V*u=N("unit"),*a=nv('A',0);
  if(!f)return perror(v[1]),1;for(int ch;(ch=getc(f))!=EOF;)putc(ch,m);fclose(m);lex(b);
  while(tk[p].k!=END)push(a,tk[p].k==DIR?leaf("dir"):decl(0));
  set(u,"items",a);push(get(u,"w"),str(tk[p].w));J(u);return 0;}
