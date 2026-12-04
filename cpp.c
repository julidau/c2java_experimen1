/* cpp.c - tiny C preprocessor. Comments are kept verbatim (not replaced by a space).
   Usage: cpp [-Idir] [-DNAME[=val]] [file]  (reads stdin if no file) */
#define _GNU_SOURCE
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <ctype.h>
#define S(a,b) !strcmp(a,b)
enum{ID,NUM,STR,PU,SP,NL};
typedef struct H{char*s;struct H*n;}H;                       /* hide set */
typedef struct T{char*s,*f;int k;H*h;struct T*n;}T;          /* token */
typedef struct M{char*n,*p[256];int fn,np,va;T*b;struct M*x;}M; /* macro */
M*ms;T*IN;char*inc[64],*cf;int ni,st[256],d;
T*tk(char*s,int n,int k,char*f,H*h){T*t=calloc(1,sizeof*t);t->s=strndup(s,n);t->k=k;t->f=f;t->h=h;return t;}
T*cp(T*t){T*c=malloc(sizeof*c);*c=*t;c->n=0;return c;}
T*dup(T*l){T*o=0,**e=&o;for(;l;l=l->n)e=&(*e=cp(l))->n;return o;}
T*cat(T*a,T*b){T*t=a;if(!a)return b;while(t->n)t=t->n;t->n=b;return a;}
T*ns(T*t){while(t&&t->k==SP)t=t->n;return t;}
T*trim(T*l){T*z=0;for(T*t=l=ns(l);t;t=t->n)if(t->k!=SP)z=t;if(z)z->n=0;return l;}
int hin(H*h,char*s){for(;h;h=h->n)if(S(h->s,s))return 1;return 0;}
H*add(H*h,char*s){H*x;if(hin(h,s))return h;x=malloc(sizeof*x);x->s=s;x->n=h;return x;}
H*uni(H*a,H*b){for(;a;a=a->n)b=add(b,a->s);return b;}
H*isect(H*a,H*b){H*r=0;for(;a;a=a->n)if(hin(b,a->s))r=add(r,a->s);return r;}
M*fm(char*n){for(M*m=ms;m;m=m->x)if(m->n&&S(m->n,n))return m;return 0;}
int pi(M*m,T*t){if(t&&t->k==ID)for(int i=0;i<m->np;i++)if(S(m->p[i],t->s))return i;return -1;}
char*P3[]={"<<=",">>=","...","->","++","--","<<",">>","<=",">=","==","!=","&&","||","*=","/=","%=","+=","-=","&=","^=","|=","##",0};
T*lex(char*p,char*f){T*o=0,**e=&o;char*r=p,*w=p;
  for(;*r;)if(*r=='\\'&&r[1]=='\n')r+=2;else*w++=*r++;*w=0;   /* line splicing */
  while(*p){char*s=p;int k=PU,i=0;
    if(*p=='\n')p++,k=NL;
    else if(*p=='/'&&p[1]=='*')p=(r=strstr(p+2,"*/"))?r+2:p+strlen(p),k=SP;
    else if(*p=='/'&&p[1]=='/')for(k=SP;*p&&*p!='\n';)p++;
    else if(isspace(*p))for(k=SP;*p!='\n'&&isspace(*p);)p++;
    else if(isdigit(*p)||*p=='.'&&isdigit(p[1]))for(k=NUM;isalnum(*p)||*p=='_'||*p=='.'||strchr("+-",*p)&&strchr("eEpP",p[-1]);)p++;
    else if(isalpha(*p)||*p=='_'){for(k=ID;isalnum(*p)||*p=='_';)p++;
      if((*p=='"'||*p=='\'')&&(p-s==1&&strchr("LuU",*s)||p-s==2&&*s=='u'&&s[1]=='8'))goto q;}
    else if(*p=='"'||*p=='\''){q:k=STR;for(char c=*p++;*p&&*p!=c&&*p!='\n';)p+=*p=='\\'&&p[1]?2:1;if(*p&&*p!='\n')p++;}
    else{for(;P3[i]&&strncmp(p,P3[i],strlen(P3[i]));i++);p+=P3[i]?strlen(P3[i]):1;}
    e=&(*e=tk(s,p-s,k,f,0))->n;}
  return o;}
char*rd(char*f){FILE*F=fopen(f,"r"),*m;char*b;size_t n;int c,l='\n';if(!F)return 0;m=open_memstream(&b,&n);
  while((c=getc(F))!=EOF)putc(l=c,m);if(l!='\n')putc('\n',m);fclose(m);fclose(F);return b;}
T*str(T*a){char*b;size_t n;int sp=0;FILE*m=open_memstream(&b,&n);putc('"',m);
  for(;a;a=a->n)if(a->k>=SP)sp=1;else{if(sp)putc(' ',m);sp=0;
    for(char*s=a->s;*s;s++){if(a->k==STR&&(*s=='"'||*s=='\\'))putc('\\',m);putc(*s,m);}}
  putc('"',m);fclose(m);return tk(b,n,STR,0,0);}
T*glue(T*a,T*b){char*s;asprintf(&s,"%s%s",a->s,b->s);T*r=lex(s,a->f);for(T*t=r;t;t=t->n)t->h=isect(a->h,b->h);return r;}
T*expand(T*in);
T*subst(M*m,T**A,H*hs){T*o=0,**e=&o,*r,**z;int em=0,pm;
  for(T*t=m->b;t;t=t->n){T*x=t->n;int i=pi(m,t),j=pi(m,x);pm=em;em=0;
    if(m->fn&&S(t->s,"#")&&j>=0)*e=str(A[j]),t=x;
    else if(S(t->s,"##")&&x){r=j>=0?dup(A[j]):cp(x);t=x;em=!r&&pm;
      if(r&&o&&!pm){for(z=&o;(*z)->n;)z=&(*z)->n;*z=glue(*z,r);while(*z)z=&(*z)->n;*z=r->n;e=z;}else*e=r;}
    else if(i>=0)*e=x&&S(x->s,"##")?em=!A[i],dup(A[i]):expand(dup(A[i]));
    else*e=cp(t);
    while(*e)e=&(*e)->n;}
  for(T*t=o;t;t=t->n)t->h=uni(hs,t->h);return o;}
T*expand(T*in){T*o=0,**e=&o,*t,*q;M*m;
  while((t=in)){in=t->n;t->n=0;
    if(t->k==ID&&!hin(t->h,t->s)&&(m=fm(t->s))){
      if(!m->fn){in=cat(subst(m,0,add(t->h,m->n)),in);continue;}
      for(q=in;q&&q->k>=SP;)q=q->n;
      if(q&&S(q->s,"(")){T*A[256]={0},**ae=A;int na=0,dp=0;
        for(q=q->n;q&&(dp||!S(q->s,")"));q=q->n){dp+=S(q->s,"(")-S(q->s,")");
          if(!dp&&S(q->s,",")&&!(m->va&&na>=m->np-1)){ae=&A[++na];continue;}
          T*c=cp(q);if(c->k==NL)c->k=SP,c->s=" ";*ae=c;ae=&c->n;}
        if(!q)fprintf(stderr,"unterminated call to %s\n",t->s),exit(1);
        for(int i=0;i<=na;i++)A[i]=trim(A[i]);
        in=cat(subst(m,A,add(isect(t->h,q->h),m->n)),q->n);continue;}}
    *e=t;e=&t->n;}
  return o;}
T*X;void nx(){X=X?ns(X->n):0;}
char*O[]={"?","||","&&","|","^","&","==","!=","<",">","<=",">=","<<",">>","+","-","*","/","%",0};
int pr(T*t){if(t&&t->k==PU)for(int i=0;O[i];i++)if(S(O[i],t->s))return"12345677888899::;;;"[i]-'0';return 0;}
long E(int p);
long U(){char*s,*c;int k;if(!X)return 0;s=X->s;k=X->k;nx();
  if(S(s,"(")){long v=E(1);nx();return v;}
  if(S(s,"!"))return!U();if(S(s,"-"))return-U();if(S(s,"+"))return U();if(S(s,"~"))return~U();
  if(k==NUM)return strtoull(s,0,0);
  if(k==STR&&*s=='\'')return s[1]-'\\'?s[1]:(c=strchr("n\nt\tr\r0\0",s[2]))?c[1]:s[2];
  return 0;}
long E(int p){long a=U(),b,c;int q;char*o;
  while((q=pr(X))>=p){o=X->s;nx();
    if(q==1){b=E(1);nx();c=E(1);a=a?b:c;continue;}
    b=E(q+1);
    a=*o=='|'?o[1]?a||b:a|b:*o=='&'?o[1]?a&&b:a&b:*o=='^'?a^b:*o=='='?a==b:*o=='!'?a!=b:
      *o=='<'?o[1]=='<'?a<<b:o[1]?a<=b:a<b:*o=='>'?o[1]=='>'?a>>b:o[1]?a>=b:a>b:
      *o=='+'?a+b:*o=='-'?a-b:*o=='*'?a*b:!b?0:*o=='/'?a/b:a%b;}
  return a;}
long eval(T*r){T*o=0,**e=&o;
  for(;r;r=r->n)if(r->k==ID&&S(r->s,"defined")){int p=S((r=ns(r->n))->s,"(");if(p)r=ns(r->n);
      e=&(*e=tk(fm(r->s)?"1":"0",1,NUM,0,0))->n;if(p)r=ns(r->n);}
    else e=&(*e=cp(r))->n;
  X=ns(expand(o));return E(1);}
void def(T*t){M*m=calloc(1,sizeof*m);T*b=t->n,*pv=0,**e=&m->b;m->n=t->s;
  if(b&&S(b->s,"(")){for(m->fn=1,b=b->n;b&&!S(b->s,")");b=b->n)
      if(b->k==ID)m->p[m->np++]=b->s;else if(S(b->s,"..."))m->va=1,m->p[m->np++]="__VA_ARGS__";
    b=b?b->n:0;}
  for(b=trim(b);b;b=b->n){T*x=ns(b);    /* drop whitespace around ## and after # */
    if(b->k==SP&&(S(x->s,"##")||pv&&(S(pv->s,"##")||m->fn&&S(pv->s,"#"))))continue;
    e=&(*e=pv=cp(b))->n;}
  m->x=ms;ms=m;}
void incl(T*r){char*b,p[4096],*s=0,*z;size_t n;FILE*m=open_memstream(&b,&n);int q;
  if(r->k!=STR&&!S(r->s,"<"))r=ns(expand(dup(r)));
  if((q=r->k==STR))fwrite(r->s+1,1,strlen(r->s)-2,m);else for(r=r->n;r&&!S(r->s,">");r=r->n)fputs(r->s,m);
  fclose(m);
  if(q||*b=='/')strcpy(p,cf),z=strrchr(p,'/'),strcpy(z&&*b!='/'?z+1:p,b),s=rd(p);
  for(int i=0;!s&&i<ni;i++)sprintf(p,"%s/%s",inc[i],b),s=rd(p);
  if(!s)fprintf(stderr,"%s: cannot include %s\n",cf,b),exit(1);
  char*a,*z2;asprintf(&a,"# 1 \"%s\"\n",p);asprintf(&z2,"# 1 \"%s\"\n",cf);     /* line markers */
  IN=cat(lex(a,strdup(p)),cat(lex(s,strdup(p)),cat(lex(z2,cf),IN)));}
void dir(T*l){T**p,*r;char*s;int sk=st[d];
  for(p=&l;*p;p=&(*p)->n)if((*p)->k==NL){*p=0;break;}
  if(!(l=ns(l)))return;s=l->s;r=ns(l->n);
  if(S(s,"if")||S(s,"ifdef")||S(s,"ifndef"))d++,st[d]=sk?2:(s[2]?!fm(r->s)==(s[2]=='n'):eval(r)!=0)?0:1;
  else if(S(s,"elif"))st[d]=st[d]==1?!eval(r):2;
  else if(S(s,"else"))st[d]=st[d]==1?0:2;
  else if(S(s,"endif"))d--;
  else if(sk);
  else if(S(s,"define"))def(r);
  else if(S(s,"undef")){M*m=fm(r->s);if(m)m->n=0;}
  else if(S(s,"include"))incl(r);
  else if(S(s,"error")){fputs("#",stderr);for(;l;l=l->n)fputs(l->s,stderr);fputs("\n",stderr);exit(1);}
  else for(putchar('#');l;l=l->n)fputs(l->s,stdout);}
void out(T*l){for(;l;l=l->n)fputs(l->s,stdout);}
int main(int c,char**v){char*f=0,*b,*q;T*ch=0,**ce=&ch,*l,*h;
  for(int i=1;i<c;i++)if(!strncmp(v[i],"-I",2))inc[ni++]=v[i][2]?v[i]+2:v[++i];
    else if(!strncmp(v[i],"-D",2)){asprintf(&b,"%s%s",v[i]+2,strchr(v[i],'=')?"":" 1");
      if((q=strchr(b,'=')))*q=' ';def(lex(b,""));}
    else f=v[i];
  inc[ni++]="/usr/local/include";inc[ni++]="/usr/include";
  if(!(b=rd(f?f:"/dev/stdin")))return perror(f),1;
  asprintf(&q,"# 1 \"%s\"\n",f?f:"<stdin>");
  for(IN=cat(lex(q,""),lex(b,f?f:"<stdin>"));(l=IN);){
    for(h=l;h->n&&h->k!=NL;)h=h->n;IN=h->n;h->n=0;          /* pop one line */
    if((h=ns(l))&&h->k==PU&&S(h->s,"#")){out(expand(ch));ch=0;ce=&ch;cf=h->f;dir(h->n);putchar('\n');}
    else if(st[d])putchar('\n');
    else for(*ce=l;*ce;)ce=&(*ce)->n;}
  out(expand(ch));return 0;}
