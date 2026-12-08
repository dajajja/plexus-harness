(function(){const t=document.createElement("link").relList;if(t&&t.supports&&t.supports("modulepreload"))return;for(const o of document.querySelectorAll('link[rel="modulepreload"]'))a(o);new MutationObserver(o=>{for(const s of o)if(s.type==="childList")for(const c of s.addedNodes)c.tagName==="LINK"&&c.rel==="modulepreload"&&a(c)}).observe(document,{childList:!0,subtree:!0});function n(o){const s={};return o.integrity&&(s.integrity=o.integrity),o.referrerPolicy&&(s.referrerPolicy=o.referrerPolicy),o.crossOrigin==="use-credentials"?s.credentials="include":o.crossOrigin==="anonymous"?s.credentials="omit":s.credentials="same-origin",s}function a(o){if(o.ep)return;o.ep=!0;const s=n(o);fetch(o.href,s)}})();const Le={plus:'<path d="M12 5v14M5 12h14"/>',search:'<circle cx="11" cy="11" r="7"/><path d="M21 21l-4.3-4.3"/>',list:'<path d="M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01"/>',file:'<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6"/>',code:'<path d="M16 18l6-6-6-6M8 6l-6 6 6 6"/>',globe:'<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c3 3 3 15 0 18M12 3c-3 3-3 15 0 18"/>',model:'<circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3M4.9 4.9l2.1 2.1M17 17l2.1 2.1M19.1 4.9L17 7M7 17l-2.1 2.1" opacity=".5"/>',mode:'<rect x="3" y="8" width="18" height="8" rx="4"/><circle cx="15" cy="12" r="2.6"/>',shield:'<path d="M12 2l8 4v6c0 5-3.5 8.5-8 10-4.5-1.5-8-5-8-10V6z"/>',build:'<path d="M22 2L11 13M22 2l-7 20-4-9-9-4 20-7z"/>',settings:'<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/>',profile:'<path d="M20 21a8 8 0 0 0-16 0"/><circle cx="12" cy="7" r="4"/>',logout:'<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4M16 17l5-5-5-5M21 12H9"/>',collapse:'<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M15 4v16"/>',filter:'<path d="M3 5h18l-7 8v5l-4 2v-7z"/>',folder:'<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',send:'<path d="M12 19V5M5 12l7-7 7 7"/>',copy:'<rect x="9" y="9" width="12" height="12" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>',thumbsup:'<path d="M7 10v12H4V10zM7 10l4-7a2 2 0 0 1 2 2v3h5.4a2 2 0 0 1 2 2.4l-1.4 7a2 2 0 0 1-2 1.6H7"/>',thumbsdown:'<path d="M17 14V2h3v12zM17 14l-4 7a2 2 0 0 1-2-2v-3H5.6a2 2 0 0 1-2-2.4l1.4-7a2 2 0 0 1 2-1.6H17"/>',share:'<circle cx="12" cy="5" r="2.5"/><circle cx="5" cy="19" r="2.5"/><circle cx="19" cy="19" r="2.5"/><path d="M10 7l-3.5 9M14 7l3.5 9"/>',doc:'<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6M9 13h6M9 17h6"/>',think:'<circle cx="12" cy="12" r="9"/><path d="M9 10h.01M15 10h.01M9 15c1 1 5 1 6 0"/>',dot:'<circle cx="12" cy="12" r="4" fill="currentColor" stroke="none"/>',stop:'<rect x="6.5" y="6.5" width="11" height="11" rx="2.5" fill="currentColor" stroke="none"/>',download:'<path d="M12 3v12M6 11l6 6 6-6M4 21h16"/>'};function L(e,t=16){return`<svg viewBox="0 0 24 24" width="${t}" height="${t}" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${Le[e]}</svg>`}function T(e){return e.replace(/[&<>"']/g,t=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"})[t])}const oe=/^https?:\/\//i;function J(e){const t=[];let n=e.replace(/`([^`]+)`/g,(a,o)=>(t.push(o),`\0${t.length-1}\0`));return n=T(n),n=n.replace(/!\[([^\]]*)\]\(([^)\s]+)\)/g,(a,o,s)=>oe.test(s)?`<img class="md-img" src="${s}" alt="${o}" loading="lazy">`:a),n=n.replace(/\[([^\]]+)\]\(([^)\s]+)\)/g,(a,o,s)=>oe.test(s)?`<a class="md-link" href="${s}" target="_blank" rel="noreferrer">${o}</a>`:a),n=n.replace(/(^|[\s(（])(https?:\/\/[^\s<)）]+)/g,(a,o,s)=>`${o}<a class="md-link" href="${s}" target="_blank" rel="noreferrer">${s}</a>`),n=n.replace(/\*\*\*([^*]+)\*\*\*/g,"<b><i>$1</i></b>"),n=n.replace(/\*\*([^*]+)\*\*/g,"<b>$1</b>"),n=n.replace(/(^|[^*\w])\*([^*\s][^*]*?)\*(?=[^*\w]|$)/g,"$1<i>$2</i>"),n=n.replace(/~~([^~]+)~~/g,"<s>$1</s>"),n=n.replace(/\u0000(\d+)\u0000/g,(a,o)=>`<code class="md-code">${T(t[Number(o)]??"")}</code>`),n}function Ce(e,t){return`<div class="md-code-block"><div class="md-code-bar"><span class="md-code-lang">${T(t||"text")}</span><button class="md-copy" type="button" title="复制代码">复制</button></div><pre class="md-pre"><code>${T(e)}</code></pre></div>`}function Y(e){let t=e.trim();return t.startsWith("|")&&(t=t.slice(1)),t.endsWith("|")&&(t=t.slice(0,-1)),t.split(new RegExp("(?<!\\\\)\\|")).map(n=>n.replace(/\\\|/g,"|").trim())}function Te(e){const t=e.trim();return t.includes("-")?/^\|?[\s:|-]+\|?$/.test(t)&&Y(t).every(n=>/^:?-+:?$/.test(n)):!1}function je(e){const t=e.trim(),n=t.startsWith(":"),a=t.endsWith(":");return n&&a?"center":a?"right":n?"left":""}function Ae(e,t,n){const a=(c,f,b)=>`<${c}${t[b]?` style="text-align:${t[b]}"`:""}>${J(f)}</${c}>`,o=e.map((c,f)=>a("th",c,f)).join(""),s=n.map(c=>`<tr>${e.map((f,b)=>a("td",c[b]??"",b)).join("")}</tr>`).join("");return`<table class="md-table"><thead><tr>${o}</tr></thead><tbody>${s}</tbody></table>`}function qe(e){const t=/^\[([ xX])\]\s+(.*)$/.exec(e);return t?`<span class="md-task">${(t[1]??"").toLowerCase()==="x"?"☑":"☐"}</span> ${J(t[2]??"")}`:J(e)}function me(e,t,n){const a=e[t],o=a.ordered?"ol":"ul",s=a.ordered?"md-ol":"md-ul";let c="",f=t;for(;f<e.length;){const b=e[f];if(b.indent<n||b.ordered!==a.ordered)break;let m=qe(b.text),v=f+1;const k=e[v];if(k&&k.indent>n){const h=me(e,v,k.indent);m+=h.html,v=h.next}c+=`<li>${m}</li>`,f=v}return{html:`<${o} class="${s}">${c}</${o}>`,next:f}}function He(e){let t="",n=0;for(;n<e.length;){const a=me(e,n,e[n].indent);t+=a.html,n=a.next}return t}function Ne(e,t){const n=[];let a=t;for(;a<e.length;){const o=e[a]??"",s=/^(\s*)([-*+]|\d{1,9}[.)])\s+(.*)$/.exec(o);if(s){n.push({indent:(s[1]??"").replace(/\t/g,"  ").length,ordered:/^\d/.test(s[2]??""),text:s[3]??""}),a+=1;continue}const c=n[n.length-1];if(c&&/^\s{2,}\S/.test(o)){c.text+=" "+o.trim(),a+=1;continue}break}return{html:He(n),next:a}}function ne(e){const t=e.replace(/\r\n?/g,`
`).split(`
`),n=[],a=[],o=()=>{a.length&&(n.push(`<p>${a.map(J).join("<br/>")}</p>`),a.length=0)};let s=0;for(;s<t.length;){const c=t[s]??"",f=/^\s{0,3}(`{3,}|~{3,})\s*([\w+#.-]*)\s*$/.exec(c);if(f){o();const m=f[1],v=f[2]??"",k=new RegExp("^\\s{0,3}"+m[0]+"{"+m.length+",}\\s*$"),h=[];for(s+=1;s<t.length;){const l=t[s]??"";if(k.test(l)){s+=1;break}h.push(l),s+=1}n.push(Ce(h.join(`
`),v));continue}if(!c.trim()){o(),s+=1;continue}const b=/^\s{0,3}(#{1,6})\s+(.*?)\s*#*\s*$/.exec(c);if(b){o();const m=b[1].length,v=m<=2?"h2":m===3?"h3":"h4";n.push(`<${v} class="md-${v}">${J(b[2]??"")}</${v}>`),s+=1;continue}if(/^\s{0,3}([-*_])(\s*\1){2,}\s*$/.test(c)){o(),n.push('<hr class="md-hr">'),s+=1;continue}if(/^\s{0,3}>\s?/.test(c)){o();const m=[];for(;s<t.length&&/^\s{0,3}>\s?/.test(t[s]??"");)m.push((t[s]??"").replace(/^\s{0,3}>\s?/,"")),s+=1;n.push(`<blockquote class="md-quote">${ne(m.join(`
`))}</blockquote>`);continue}if(c.includes("|")&&Te(t[s+1]??"")){o();const m=Y(c),v=Y(t[s+1]??"").map(je);s+=2;const k=[];for(;s<t.length&&(t[s]??"").trim()&&(t[s]??"").includes("|");)k.push(Y(t[s]??"")),s+=1;n.push(Ae(m,v,k));continue}if(/^\s*([-*+]|\d{1,9}[.)])\s+/.test(c)){o();const m=Ne(t,s);n.push(m.html),s=m.next;continue}a.push(c.trim()),s+=1}return o(),n.join(`
`)}function ie(e,t,n={}){const a=document.createElement("aside");a.className="side";const o=n.collapsed===!0,s=e.map(c=>`
    <div class="proj-row">
      <button class="proj ${c.active?"active":""}" data-sid="${T(c.id)}" title="${T(c.title)}">
        ${L("folder",16)}<span>${T(c.title)}</span>
      </button>
      <span class="proj-acts">
        <button class="pact" data-rename="${T(c.id)}" title="重命名会话">改名</button>
        <button class="pact danger" data-del="${T(c.id)}" title="删除会话">删除</button>
      </span>
    </div>`).join("");return a.innerHTML=`
    <div class="side-brand">
      <img class="side-logo" src="./plexus-logo-black.png" alt="Plexus">
      <span class="side-name">plexus<span class="harness-tag">HARNESS</span></span>
      <button class="side-collapse" type="button"
              title="${o?"展开侧栏":"收起侧栏"}"
              aria-label="${o?"展开侧栏":"收起侧栏"}"
              aria-expanded="${o?"false":"true"}">${L("collapse",18)}</button>
    </div>

    <button class="new-session" data-act="new">
      ${L("plus",16)}<span>新会话</span>
    </button>

    <div class="workspace-head">
      <span class="workspace-label">工作区</span>
      <span class="workspace-tools">
        <button class="wtool" data-act="搜索" title="搜索">${L("search",16)}</button>
        <button class="wtool" data-act="filter" title="过滤">${L("filter",16)}</button>
        <button class="wtool" data-act="新建" title="新建项目">${L("folder",16)}</button>
      </span>
    </div>

    <div class="proj-list">
      ${s||`<div class="proj-row"><button class="proj active">${L("folder",16)}<span>Plexus Harness</span></button></div>`}
    </div>

    <div class="side-foot">
      <button class="foot-item" data-act="设置">${L("settings",16)}<span>设置</span></button>
    </div>
  `,a.querySelector('[data-act="new"]').addEventListener("click",t.onNewSession),a.querySelector(".side-collapse").addEventListener("click",t.onToggleSidebar),a.querySelectorAll("[data-sid]").forEach(c=>{const f=c.getAttribute("data-sid");c.addEventListener("click",()=>t.onSelectSession(f)),c.addEventListener("dblclick",()=>t.onRenameSession(f))}),a.querySelectorAll("[data-rename]").forEach(c=>{c.addEventListener("click",f=>{f.stopPropagation(),t.onRenameSession(c.getAttribute("data-rename"))})}),a.querySelectorAll("[data-del]").forEach(c=>{c.addEventListener("click",f=>{f.stopPropagation(),t.onDeleteSession(c.getAttribute("data-del"))})}),a.querySelectorAll("[data-act]").forEach(c=>{c.getAttribute("data-act")!=="new"&&c.addEventListener("click",()=>{const f=c.getAttribute("data-act");t.onAction(f==="filter"||f==="新建"?"工作区":f)})}),a}function he(e,t,n){var m;const a=document.createElement("div");a.className="modal-mask",a.innerHTML=e;let o=!1;function s(){o||(o=!0,document.removeEventListener("keydown",b,!0),a.remove())}function c(v){var l;const k=a.querySelector(".modal-err");k&&(k.textContent=v);const h=a.querySelector(".modal");h==null||h.classList.add("shake"),window.setTimeout(()=>h==null?void 0:h.classList.remove("shake"),220),(l=a.querySelector(".modal-input"))==null||l.focus()}function f(){s(),t()}function b(v){v.key==="Escape"?(v.preventDefault(),f()):v.key==="Enter"&&n&&(v.preventDefault(),n())}return(m=a.querySelector('[data-act="cancel"]'))==null||m.addEventListener("click",f),a.addEventListener("click",v=>{v.target===a&&f()}),document.addEventListener("keydown",b,!0),document.body.appendChild(a),{mask:a,close:s,fail:c}}function fe(e){const t=e.maxLength??40,{mask:n,close:a,fail:o}=he(`
    <div class="modal" role="dialog" aria-modal="true" aria-label="${e.title}">
      <div class="modal-title">${e.title}</div>
      <div class="modal-sub">${e.sub??""}</div>
      <input class="modal-input" type="text" maxlength="${t}"
             placeholder="例如：Steam 库整理" aria-label="会话昵称" />
      <div class="modal-err"></div>
      <div class="modal-actions">
        <button class="mbtn ghost" type="button" data-act="cancel">取消</button>
        <button class="mbtn primary" type="button" data-act="ok">${e.confirmLabel??"创建"}</button>
      </div>
    </div>`,()=>{var b;return(b=e.onCancel)==null?void 0:b.call(e)},()=>f()),s=n.querySelector(".modal-input"),c=n.querySelector(".modal-err");s.value=e.defaultValue??"";function f(){var m;const b=s.value.trim();if(!b)return o("请输入会话昵称");if((m=e.taken)!=null&&m.call(e,b))return o("已有同名会话，换个昵称吧");a(),e.onConfirm(b)}return s.addEventListener("input",()=>{c.textContent=""}),n.querySelector('[data-act="ok"]').addEventListener("click",f),s.focus(),s.select(),a}function De(e){const{mask:t,close:n}=he(`
    <div class="modal" role="dialog" aria-modal="true" aria-label="${e.title}">
      <div class="modal-title">${e.title}</div>
      <div class="modal-sub">${e.message??""}</div>
      <div class="modal-err"></div>
      <div class="modal-actions">
        <button class="mbtn ghost" type="button" data-act="cancel">取消</button>
        <button class="mbtn ${e.danger?"danger":"primary"}" type="button" data-act="ok">
          ${e.confirmLabel??"确定"}
        </button>
      </div>
    </div>`,()=>{var o;return(o=e.onCancel)==null?void 0:o.call(e)},()=>a());function a(){n(),e.onConfirm()}return t.querySelector('[data-act="ok"]').addEventListener("click",a),window.setTimeout(()=>{var o;return(o=t.querySelector('[data-act="ok"]'))==null?void 0:o.focus()},0),n}function Be(e){return fe({title:"新建会话",sub:"给这次会话起个昵称，方便在左侧列表里区分。",confirmLabel:"创建",...e})}const ve="plexus.state.v1";function Pe(){try{const e=localStorage.getItem(ve);if(!e)return null;const t=JSON.parse(e);if((t==null?void 0:t.version)!==1||!Array.isArray(t.sessions))return null;const n=t.sessions.filter(a=>!!a&&typeof a.id=="string"&&typeof a.title=="string"&&Array.isArray(a.events)).map(a=>({...a,events:a.events.filter(o=>!!o&&typeof o.kind=="string")}));return{version:1,activeId:typeof t.activeId=="string"?t.activeId:null,sessions:n,records:Array.isArray(t.records)?t.records:[]}}catch{return null}}function Ie(e){try{return localStorage.setItem(ve,JSON.stringify({version:1,...e})),!0}catch{return!1}}const be=["Plexus-Main","Plexus-V4 Flash","Plexus-Research Pro"],ge=["Read Only","Workspace Write","Full access"],re={apiBase:"http://localhost:8001",defaultModel:"Plexus-Main",defaultPerm:"Workspace Write",theme:"light"},W=[{name:"plan",label:"/plan",desc:"生成构建计划",icon:"list"},{name:"permission",label:"/permission",desc:"设置权限级别",icon:"shield"},{name:"model",label:"/model",desc:"选择模型",icon:"model"},{name:"compact",label:"/compact",desc:"压缩历史上下文",icon:"list"},{name:"export",label:"/export",desc:"导出运行轨迹",icon:"file"},{name:"feedback",label:"/feedback",desc:"反馈运行结果",icon:"profile"},{name:"goal",label:"/goal",desc:"设定本次目标",icon:"build"},{name:"help",label:"/help",desc:"查看可用命令",icon:"search"}];function Oe(e,t){var h;const n=document.createElement("div");n.className="cmd-menu",n.style.display="none";const a=e.closest(".builder");a?(a.style.position="relative",a.appendChild(n)):(h=e.parentElement)==null||h.appendChild(n);let o=0,s="";function c(){const l=s?W.filter(d=>d.name.includes(s)):W;n.innerHTML='<div class="cmd-title">命令</div>'+l.map((d,r)=>`<div class="cmd-item${r===o?" on":""}" data-cmd="${d.name}">
               ${L(d.icon,15)}
               <span class="cmd-name">${d.label}</span>
               <span class="cmd-desc">${d.desc}</span>
             </div>`).join(""),n.querySelectorAll(".cmd-item").forEach((d,r)=>{d.addEventListener("mouseenter",()=>{o=r,c()}),d.addEventListener("click",()=>{const w=d.getAttribute("data-cmd");b(),t.onCommand(w)})})}function f(){n.style.display="block",o=0,c()}function b(){n.style.display="none",t.onClose()}function m(l){const d=e.value,r=d.startsWith("/")&&!d.includes(" "),w=n.style.display==="block";if(r&&!w&&(f(),s=d.slice(1)),w)if(l.key==="ArrowDown")l.preventDefault(),o=Math.min(o+1,W.length-1),c();else if(l.key==="ArrowUp")l.preventDefault(),o=Math.max(o-1,0),c();else if(l.key==="Enter"){const g=s?W.filter(M=>M.name.includes(s)):W;g[o]&&(l.preventDefault(),b(),t.onCommand(g[o].name))}else l.key==="Escape"?(l.preventDefault(),b()):(s=d.startsWith("/")?d.slice(1):"",c())}const v=()=>{const l=e.value.startsWith("/")&&!e.value.includes(" ");l&&n.style.display!=="block"?(f(),s=e.value.slice(1),c()):!l&&n.style.display==="block"&&b()};e.addEventListener("keydown",m),e.addEventListener("input",v);const k=l=>{n.contains(l.target)||b()};return document.addEventListener("mousedown",k),()=>{e.removeEventListener("keydown",m),e.removeEventListener("input",v),document.removeEventListener("mousedown",k),n.remove()}}const ce=`
  <div class="hero-empty">
    <div class="hero-line">
      <img class="hero-logo" src="/plexus-logo-black.png" alt="">
      <div class="hero-title">万象互联 无界共生</div>
    </div>
  </div>`,Re=4;function _e(e){const t=document.createElement("div");t.className="chat",t.innerHTML=`<div class="chat-body">${ce}</div>`;const n=t.querySelector(".chat-body");let a=n.querySelector(".hero-empty");n.addEventListener("click",p=>{var E,j,A,D;const i=(j=(E=p.target)==null?void 0:E.closest)==null?void 0:j.call(E,".md-copy");if(!i)return;const S=(A=i.closest(".md-code-block"))==null?void 0:A.querySelector("pre");S&&((D=navigator.clipboard)==null||D.writeText(S.textContent||"").catch(()=>{}))});function o(){a==null||a.remove(),a=null}function s(){a||(n.insertAdjacentHTML("afterbegin",ce),a=n.querySelector(".hero-empty"))}function c(){requestAnimationFrame(()=>{n.scrollTop=n.scrollHeight})}function f(p){m=null,o();const i=document.createElement("div");i.className="msg-user",i.innerHTML=`<div class="bubble-user">${T(p)}</div>`,n.appendChild(i),c()}function b(p){o();const i=document.createElement("div");i.className="msg-ai",i.innerHTML=`
      <div class="ai-text">${ne(p)}</div>
      <div class="ai-actions">
        <button class="a-act" title="复制">${L("copy",15)}</button>
        <button class="a-act" title="赞">${L("thumbsup",15)}</button>
        <button class="a-act" title="踩">${L("thumbsdown",15)}</button>
        <button class="a-act" title="分享">${L("share",15)}</button>
      </div>`,i.querySelector('.a-act[title="复制"]').addEventListener("click",()=>{var S;(S=navigator.clipboard)==null||S.writeText(p).catch(()=>{})}),n.appendChild(i),c()}let m=null,v=null,k="",h=null;function l(p,i){const S=p.length-i;if(S<=0)return{shown:p,hidden:0};const E=Math.ceil(i/2),j=i-E;return{shown:[...p.slice(0,E),`… 省略 ${S} 行 …`,...p.slice(-j)],hidden:S}}function d(p){const i=Array.from(new Set(p.names)),S=i.slice(0,3).join("、");p.countEl.textContent=`${p.items.length} 次`,p.namesEl.textContent=i.length>3?`${S} 等 ${i.length} 种`:S,p.head.classList.toggle("has-err",p.errors>0),p.head.querySelector(".tg-err").textContent=p.errors>0?`${p.errors} 个出错`:""}function r(){if(h)return h;const p=document.createElement("div");p.className="tool-group",p.innerHTML=`
      <div class="tg-head" role="button" tabindex="0">
        <span class="tg-toggle">▸</span>
        <span class="tg-title">工具调用</span>
        <span class="tg-count"></span>
        <span class="tg-names"></span>
        <span class="tg-err"></span>
      </div>
      <div class="tg-body"></div>`;const i=p.querySelector(".tg-head");return i.addEventListener("click",()=>{const S=p.classList.toggle("open");i.querySelector(".tg-toggle").textContent=S?"▾":"▸"}),n.appendChild(p),h={el:p,head:i,countEl:i.querySelector(".tg-count"),namesEl:i.querySelector(".tg-names"),body:p.querySelector(".tg-body"),names:[],errors:0,items:[]},h}function w(p,i){const S=/^\s*(工具执行出错|命令执行失败|命令执行超时|Error|Traceback)/i.test(i),E=document.createElement("div");E.className="tg-result"+(S?" bad":"");const j=(i.trim()?i:"（无输出）").split(`
`),{shown:A,hidden:D}=l(j,Re);E.innerHTML=`<pre class="tg-pre">${T(A.join(`
`))}</pre>`+(D>0?`<button class="tg-more" type="button">展开全部 ${j.length} 行</button>`:"");const B=E.querySelector(".tg-more");return B&&B.addEventListener("click",()=>{const z=E.classList.toggle("open");E.querySelector(".tg-pre").innerHTML=T((z?j:A).join(`
`)),B.textContent=z?"收起":`展开全部 ${j.length} 行`}),p.appendChild(E),S}function g(p){const i=r();if(p.kind==="tool_call"){const A=(p.text||"").replace(/^调用\s*/,"").trim()||"tool",D=document.createElement("div");D.className="tg-item",D.innerHTML=`<div class="tg-call"><span class="tg-name">${T(A)}</span><code class="tg-args">${T(p.detail||"")}</code></div>`,i.body.appendChild(D),i.names.push(A),i.items.push({el:D,name:A,result:null}),d(i),c();return}const S=p.text||"",E=i.items[i.items.length-1],j=E?E.el:(()=>{const A=document.createElement("div");return A.className="tg-item",i.body.appendChild(A),i.items.push({el:A,name:"工具结果",result:null}),A})();w(j,S)&&(i.errors+=1),d(i),c()}function M(p){if(p.kind!=="end"&&o(),p.kind==="user"){m=null,v=null,k="",h=null,f(p.text);return}if(p.kind==="thinking"){h=null,m||(m=document.createElement("div"),m.className="trace-line think",m.innerHTML='<span class="t-toggle">▸</span><span class="t-title">Think</span><span class="t-sep"></span><span class="t-summary"></span>',n.appendChild(m));const S=m.querySelector(".t-summary");S.textContent+=p.text;const E=m.querySelector(".t-toggle");E.dataset.bound||(E.dataset.bound="1",E.addEventListener("click",()=>{const j=S.style.display==="none";S.style.display=j?"":"none",E.textContent=j?"▸":"▾"})),c();return}if(p.kind==="assistant"){v||(o(),v=document.createElement("div"),v.className="msg-ai",v.innerHTML='<div class="ai-text"></div>',n.appendChild(v),k=""),k+=p.text,v.querySelector(".ai-text").innerHTML=ne(k),c();return}if(m=null,v=null,k="",p.kind==="tool_call"||p.kind==="tool_result"){g(p);return}h=null;const i=document.createElement("div");if(p.kind==="error")i.className="trace-line err",i.innerHTML=`
        <span class="err-dot"></span>
        <span class="err-copy"><span class="err-title">本轮运行失败</span><span class="err-msg">${T(p.text)}${p.detail?" "+T(p.detail):""}</span></span>
        <span class="err-code">PI_AI_ERROR</span>`;else{const S=v;if(S){const E=k;S.insertAdjacentHTML("beforeend",`
          <div class="ai-actions">
            <button class="a-act" title="复制">${L("copy",15)}</button>
            <button class="a-act" title="赞">${L("thumbsup",15)}</button>
            <button class="a-act" title="踩">${L("thumbsdown",15)}</button>
            <button class="a-act" title="分享">${L("share",15)}</button>
          </div>`),S.querySelector('.a-act[title="复制"]').addEventListener("click",()=>{var j;(j=navigator.clipboard)==null||j.writeText(E).catch(()=>{})})}else p.text&&b(p.text);if(p.detail){const E=document.createElement("div");E.className="trace-line notice",E.innerHTML=`<span class="t-title">本轮结束</span><span class="t-sep"></span><span class="t-summary">${T(p.detail)}</span>`,n.appendChild(E)}v=null,c();return}n.appendChild(i),c()}return{el:t,controls:{append:M,addUser:f,setRunning:p=>{},clear:()=>{n.innerHTML="",m=null,v=null,k="",h=null,a=null,s()},el:t}}}function Fe(e){const t=document.createElement("div");t.className="chat-shell",t.setAttribute("data-view","chat"),t.innerHTML=`
    <header class="chat-top">
      <div class="chat-top-left">
        <span class="chat-title" title="新会话">新会话</span>
        <span class="mode-chip">${L("shield",13)}标准模式</span>
      </div>
      <div class="chat-tabs">
        <button class="ctab on" data-tab="对话">对话</button>
        <button class="ctab" data-tab="轨迹">轨迹</button>
      </div>
      <button class="session-log">Session log ${L("download",14)}</button>
    </header>

    <div class="chat-wrap"></div>
    <div class="traj-wrap" hidden></div>

    <footer class="composer-bar">
      <div class="composer">
        <textarea rows="1" placeholder="给智能体发消息"></textarea>
        <div class="composer-bottom">
          <div class="composer-tools">
            <button class="add-btn" title="新增附件">${L("plus",14)}</button>
            <div class="select-ctl perm">
              ${L("shield",14)}
              <select title="权限预设">
                ${ge.map(r=>`<option${r==="Workspace Write"?" selected":""}>${r}</option>`).join("")}
              </select>
              <span class="caret">▾</span>
            </div>
          </div>
          <div class="composer-trailing">
            <div class="select-ctl model">
              <select title="模型">
                ${be.map(r=>`<option>${r}</option>`).join("")}
              </select>
              <span class="caret">▾</span>
            </div>
            <span class="busy-dot" style="display:none"></span>
            <button class="send-btn" title="发送">${L("send",16)}</button>
          </div>
        </div>
      </div>
      <div class="status-bar" data-role="stats"></div>
    </footer>
  `;const n=t.querySelector(".chat-title"),a=t.querySelector("textarea"),o=t.querySelector(".send-btn");let s=!1;function c(){o.classList.toggle("stop",s),o.title=s?"停止":"发送",o.setAttribute("aria-label",s?"停止本轮":"发送"),o.innerHTML=L(s?"stop":"send",16)}const f=t.querySelector(".add-btn"),b=t.querySelector(".chat-wrap");c();const m=_e({onStop:e.onStop,onExport:e.onExport});b.appendChild(m.el);const v=t.querySelector(".traj-wrap"),k=t.querySelector('[data-role="stats"]');Oe(a,{onCommand:e.onCommand,onClose:()=>{}});function h(r){t.querySelectorAll(".ctab").forEach(w=>{w.classList.toggle("on",w.getAttribute("data-tab")===r)}),t.setAttribute("data-view",r==="轨迹"?"trajectory":"chat"),b.hidden=r!=="对话",v.hidden=r!=="轨迹"}t.querySelectorAll(".ctab").forEach(r=>{r.addEventListener("click",()=>{const w=r.getAttribute("data-tab")??"对话";h(w),e.onTabChange(w)})});const l=t.querySelector('select[title="权限预设"]');l&&l.addEventListener("change",()=>e.onPermChange(l.value));const d=t.querySelector('select[title="模型"]');return d&&d.addEventListener("change",()=>e.onModelChange(d.value)),f.addEventListener("click",e.onAdd),o.addEventListener("click",()=>{if(s){e.onStop();return}const r=a.value;a.value="",a.style.height="auto",e.onBuild(r,(d==null?void 0:d.value)||"")}),a.addEventListener("keydown",r=>{r.key==="Enter"&&!r.shiftKey&&!s&&(r.preventDefault(),o.click())}),a.addEventListener("input",()=>{a.style.height="auto",a.style.height=Math.min(a.scrollHeight,200)+"px"}),{el:t,controls:{setBusy:r=>{s=r,c()},setView:h,trajectoryHost:v,setStats:r=>{k.innerHTML=r.map(w=>`<span>${T(w)}</span>`).join('<span class="sep">|</span>')},setSessionTitle:r=>{const w=r.trim()||"新会话";n.textContent=w,n.title=w},clearInput:()=>{a.value="",a.focus()},input:a,console:m.controls}}}function Ue(e){const t=document.createElement("div");return t.className="page",t.innerHTML=`
    <div class="page-head">
      <h2>运行记录</h2>
      <p class="page-sub">当前会话内的所有构建，可回看完整轨迹</p>
    </div>
    <div class="stat-row">
      <div class="stat"><span class="num">${e.length}</span><span class="lbl">总构建</span></div>
      <div class="stat"><span class="num">${e.filter(n=>n.status==="done").length}</span><span class="lbl">已完成</span></div>
      <div class="stat"><span class="num">${e.reduce((n,a)=>n+a.events.length,0)}</span><span class="lbl">事件数</span></div>
    </div>
    <div class="rec-list">
      ${e.length?e.slice().reverse().map(n=>`
                  <div class="rec" data-id="${n.id}">
                    <div class="rec-top">
                      <span class="rec-status ${n.status}">${Ve(n.status)}</span>
                      <span class="rec-input">${ee(n.input)}</span>
                      <span class="rec-model">${ee(n.model)}</span>
                      <span class="rec-time">${Je(n.at)}</span>
                    </div>
                    <div class="rec-events">
                      ${n.events.map(a=>`<span class="rec-evt ${a.kind}">${We(a.kind)} · ${ee(a.text.slice(0,40))}</span>`).join("")}
                    </div>
                  </div>
                `).join(""):'<div class="empty">暂无构建记录 —— 在「构建」页发起一次任务</div>'}
    </div>
  `,t}function Ve(e){return{running:"运行中",done:"完成",stopped:"已停止",error:"出错"}[e]??e}function We(e){return{thinking:"思考",tool_call:"工具",tool_result:"结果",end:"完成"}[e]??e}function Je(e){const t=new Date(e);return`${t.getHours()}:${String(t.getMinutes()).padStart(2,"0")}`}function ee(e){return e.replace(/[&<>"']/g,t=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"})[t])}function ze(e,t){const n=document.createElement("div");n.className="page",n.innerHTML=`
    <div class="page-head">
      <h2>设置</h2>
      <p class="page-sub">配置后端连接与运行默认值</p>
    </div>
    <div class="settings-card">
      <label class="s-field">
        <span>后端 API 地址</span>
        <input class="s-input" data-k="apiBase" value="${e.apiBase}" placeholder="http://localhost:8000" />
      </label>
      <label class="s-field">
        <span>默认模型</span>
        <select class="s-input" data-k="defaultModel">
          ${be.map(o=>`<option${o===e.defaultModel?" selected":""}>${o}</option>`).join("")}
        </select>
      </label>
      <label class="s-field">
        <span>默认权限</span>
        <select class="s-input" data-k="defaultPerm">
          ${ge.map(o=>`<option${o===e.defaultPerm?" selected":""}>${o}</option>`).join("")}
        </select>
      </label>
      <label class="s-field">
        <span>主题</span>
        <div class="theme-switch">
          <button data-theme="light" class="${e.theme==="light"?"on":""}">浅色</button>
          <button data-theme="dark" class="${e.theme==="dark"?"on":""}">深色</button>
        </div>
      </label>
      <div class="s-actions">
        <button class="s-save">${L("settings",15)}保存设置</button>
      </div>
      <div class="s-tip">提示：离线（未启动后端）时使用内置演示数据，仍可完整体验交互。</div>
    </div>
  `;const a=o=>n.querySelector(`[data-k="${o}"]`);return n.querySelectorAll(".theme-switch button").forEach(o=>{o.addEventListener("click",()=>{const s=o.getAttribute("data-theme");n.querySelectorAll(".theme-switch button").forEach(c=>c.classList.remove("on")),o.classList.add("on"),document.body.setAttribute("data-theme",s)})}),n.querySelector(".s-save").addEventListener("click",()=>{const o=n.querySelector(".theme-switch .on").getAttribute("data-theme");t.onSave({apiBase:a("apiBase").value.trim()||e.apiBase,defaultModel:a("defaultModel").value,defaultPerm:a("defaultPerm").value,theme:o})}),n}const O={user:"用户",think:"Think",message:"回答",tool:"工具",error:"错误"};function Ke(e){return typeof e.time=="number"?e.time:null}function I(e,t=140){const n=e.replace(/\s+/g," ").trim();return n.length>t?n.slice(0,t)+"…":n}function Ge(e){const t=[],n=[];let a=null,o=1,s=null;const c=new Map,f=()=>s,b=()=>{const h={turn:t.length+1,stepFrom:-1,stepTo:-1,timeMs:null,records:[]};return t.push(h),n.push({start:null,end:null}),a=h,h},m=()=>a??b(),v=h=>{if(h===null)return;const l=n[n.length-1];l&&(l.start===null&&(l.start=h),l.end=h)},k=(h,l)=>{const d=m(),r=f();l!==null&&r&&r.record.timeMs===null&&(r.record.timeMs=Math.max(0,l-r.time)),h.index=o++,h.kind!=="user"&&(d.stepTo<0?(d.stepFrom=h.step,d.stepTo=h.step):(d.stepFrom=Math.min(d.stepFrom,h.step),d.stepTo=Math.max(d.stepTo,h.step))),d.records.push(h),l!==null&&(c.set(h,l),s={record:h,time:l})};for(const h of e){const l=h,d=Ke(l),r=l.step??0;switch(l.kind!=="user"&&v(d),l.kind){case"user":{b(),s=null,v(d),k({index:0,kind:"user",label:O.user,step:r,text:I(l.text),detail:l.text,isError:!1,timeMs:null,chars:l.text.length},d);break}case"thinking":{const w=m(),g=w.records[w.records.length-1];if(g&&g.kind==="think"&&g.step===r){g.detail+=l.text,g.text=I(g.detail),g.chars=g.detail.length;const M=f();d!==null&&M&&M.record===g&&(g.timeMs=Math.max(0,d-(c.get(g)??d)),s={record:g,time:d})}else k({index:0,kind:"think",label:O.think,step:r,text:I(l.text),detail:l.text,isError:!1,timeMs:null,chars:l.text.length},d);break}case"assistant":{const w=m(),g=w.records[w.records.length-1];if(g&&g.kind==="message"&&g.step===r){g.detail+=l.text,g.text=I(g.detail),g.chars=g.detail.length;const M=f();d!==null&&M&&M.record===g&&(g.timeMs=Math.max(0,d-(c.get(g)??d)),s={record:g,time:d})}else k({index:0,kind:"message",label:O.message,step:r,text:I(l.text),detail:l.text,isError:!1,timeMs:null,chars:l.text.length},d);break}case"tool_call":{const w=(l.text||"").replace(/^调用\s*/,"").trim()||"tool";k({index:0,kind:"tool",label:O.tool,step:r,text:I(l.detail||""),detail:l.detail||"",name:w,args:l.detail,isError:!1,timeMs:null,chars:0},d);break}case"tool_result":{const g=[...m().records].reverse().find(M=>M.kind==="tool"&&M.result===void 0);if(g){g.result=l.text,g.isError=/^\s*(工具执行出错|命令执行失败|命令执行超时|Error|Traceback)/i.test(l.text);const M=f();d!==null&&M&&M.record===g&&(g.timeMs=Math.max(0,d-M.time),s={record:g,time:d})}else k({index:0,kind:"tool",label:O.tool,step:r,text:I(l.text),detail:l.text,result:l.text,isError:!0,timeMs:null,chars:0},d);break}case"error":{k({index:0,kind:"error",label:O.error,step:r,text:I(l.text),detail:l.text,isError:!0,timeMs:null,chars:l.text.length},d);break}}}return t.forEach((h,l)=>{const d=n[l];d&&d.start!==null&&d.end!==null&&(h.timeMs=Math.max(0,d.end-d.start))}),t}function Ye(e,t={}){const n=document.createElement("div");n.className="traj";const a=Ge(e),o=a.reduce((l,d)=>l+d.records.length,0);n.innerHTML=`
    <div class="traj-bar" role="toolbar" aria-label="轨迹工具栏">
      <button class="tbar" type="button" data-act="turns" title="展开/收起所有轮次">⊟ 轮次</button>
      <button class="tbar" type="button" data-act="calls" title="展开/收起所有工具调用">⊟ 调用</button>
      <span class="traj-count" data-role="count">${a.length} 轮 · ${o} 条记录</span>
      <span class="traj-search">
        <input type="search" class="traj-search-input" placeholder="搜索" aria-label="搜索轨迹" />
      </span>
    </div>
    <div class="traj-body"></div>`;const s=n.querySelector(".traj-body"),c=n.querySelector('[data-role="count"]'),f=n.querySelector(".traj-search-input");function b(l){const d=[`调用 ${T(l.name??"tool")}`];return l.args&&d.push(`<pre class="traj-pre">${T(l.args)}</pre>`),l.result!==void 0&&(d.push('<div class="traj-detail-label">结果</div>'),d.push(`<pre class="traj-pre${l.isError?" bad":""}">${T(l.result||"（无输出）")}</pre>`)),d.join("")}function m(){const l=f.value.trim().toLowerCase();let d=0;s.innerHTML=a.map(r=>{const w=r.records.map(i=>{const S=[i.label,i.name??"",i.text,i.detail,i.args??"",i.result??""].join(" ").toLowerCase(),E=!l||S.includes(l);E&&(d+=1);const j=i.timeMs===null?"—":`${i.timeMs} ms`,A=i.kind==="message"||i.kind==="think"?`${i.chars} 字符`:"";return`
          <div class="traj-item${E?"":" hide"}" data-kind="${i.kind}"${i.isError?' data-error="true"':""}>
            <button class="traj-row" type="button">
              <span class="traj-idx">#${i.index}</span>
              <span class="traj-tag tag-${i.kind}">${i.label}</span>
              <span class="traj-main">
                ${i.name?`<span class="traj-name">${T(i.name)}</span>`:""}
                <span class="traj-text">${T(i.text)}</span>
              </span>
              <span class="traj-metrics">${A}</span>
              <span class="traj-time">${j}</span>
            </button>
            <div class="traj-detail" hidden>
              ${i.kind==="tool"?b(i):`<pre class="traj-pre">${T(i.detail||i.text||"（空）")}</pre>`}
            </div>
          </div>`}).join(""),g=l?r.records.some(i=>[i.label,i.name??"",i.text,i.detail,i.args??"",i.result??""].join(" ").toLowerCase().includes(l)):!0,M=r.stepTo<0?"":r.stepFrom===r.stepTo?`步骤 ${r.stepFrom}`:`步骤 ${r.stepFrom}–${r.stepTo}`,N=r.timeMs===null?"—":`${r.timeMs} ms`,p=[`${r.records.length} 条`,M,N].filter(Boolean).join(" · ");return`
        <section class="traj-turn${g?"":" hide"}" data-open="true">
          <button class="traj-turn-head" type="button">
            <span class="traj-caret">▾</span>
            <span class="traj-turn-title">第 ${r.turn} 轮</span>
            <span class="traj-turn-meta">${p}</span>
          </button>
          <div class="traj-rows">${w}</div>
        </section>`}).join("")||'<div class="traj-empty">这个会话还没有轨迹（发一条消息就有了）</div>',l?c.textContent=`匹配 ${d} 条 / 共 ${o} 条`:c.textContent=`${a.length} 轮 · ${o} 条记录`,s.querySelectorAll(".traj-turn-head").forEach(r=>{r.addEventListener("click",()=>{const w=r.closest(".traj-turn"),g=w.getAttribute("data-open")==="true";w.setAttribute("data-open",g?"false":"true"),r.querySelector(".traj-caret").textContent=g?"▸":"▾"})}),s.querySelectorAll(".traj-row").forEach(r=>{r.addEventListener("click",()=>{const w=r.closest(".traj-item"),g=w.querySelector(".traj-detail"),M=!g.hidden;g.hidden=M,w.classList.toggle("open",!M)})})}function v(l,d,r){const w=Array.from(n.querySelectorAll(l)),g=N=>d==="data-open"?N.getAttribute("data-open")!=="false":!N.hidden,M=w.some(g);w.forEach(N=>{var p;if(d==="data-open"){N.setAttribute("data-open",M?"false":"true");const i=N.querySelector(".traj-caret");i&&(i.textContent=M?"▸":"▾")}else N.hidden=M,(p=N.closest(".traj-item"))==null||p.classList.toggle("open",!M)}),r.textContent=`${M?"⊞":"⊟"} ${r.dataset.label}`}const k=n.querySelector('[data-act="turns"]'),h=n.querySelector('[data-act="calls"]');return k.dataset.label="轮次",h.dataset.label="调用",k.addEventListener("click",()=>v(".traj-turn","data-open",k)),h.addEventListener("click",()=>v(".traj-detail","data-hidden",h)),f.addEventListener("input",m),m(),n}function Xe(e){return typeof e.time=="number"?e.time:null}function Qe(e){let t=0,n=0,a=0;const o=new Set;let s=!1,c=!1;const f=new Map;let b=0,m=null,v=0,k=!1,h=null,l=null,d=!1;const r=p=>{if(p===null)return;const i=f.get(b);i?i.last=p:f.set(b,{first:p,last:p})};for(const p of e){const i=Xe(p),S=p.step??0;switch(p.kind){case"user":t+=1,b+=1,n+=p.text.length,h=i,l=null,d=!1;break;case"thinking":case"assistant":{s=!0,o.add(`${b}:${S}`),p.kind==="assistant"&&(a+=p.text.length),i!==null&&(c=!0),!d&&i!==null&&h!==null&&(l=i-h,d=!0);break}case"tool_call":o.add(`${b}:${S}`),s=!0,i!==null&&(c=!0),m=i;break;case"tool_result":{o.add(`${b}:${S}`),s=!0,i!==null&&(c=!0),m!==null&&i!==null&&(v+=Math.max(0,i-m),k=!0),m=null;break}}r(i)}let w=0,g=!1;for(const p of f.values())p.last>=p.first&&(w+=p.last-p.first,g=!0);const N=g&&c?Math.max(0,w-(k?v:0)):null;return{turns:t||(s?1:0),steps:o.size,llmMs:N,toolMs:k?v:null,firstTokenMs:d?l:null,inputChars:n,outputChars:a}}function te(e){if(e===null||!Number.isFinite(e))return"—";if(e<1e3)return`${Math.round(e)} ms`;if(e<6e4)return`${(e/1e3).toFixed(1)}s`;const t=Math.floor(e/6e4),n=Math.round(e%6e4/1e3);return`${t}m${n}s`}function Ze(e){const t=[`${e.turns} 轮 · ${e.steps} 步`],n=[];return e.llmMs!==null&&n.push(`LLM ${te(e.llmMs)}`),e.toolMs!==null&&n.push(`工具 ${te(e.toolMs)}`),n.length&&t.push(n.join(" · ")),e.firstTokenMs!==null&&t.push(`首 token ${te(e.firstTokenMs)}`),(e.inputChars>0||e.outputChars>0)&&t.push(`输入 ${e.inputChars} 字 · 输出 ${e.outputChars} 字`),t}let R=null,X=null;async function _(e){if(R!==null)return R;try{const t=new AbortController,n=setTimeout(()=>t.abort(),1500),a=await fetch(`${e.apiBase}/api/health`,{signal:t.signal});if(clearTimeout(n),R=a.ok,a.ok){const o=await a.json().catch(()=>null);X=o!==null&&o.sessions===void 0}}catch{R=!1,X=null}return R}function et(){return X===!0}function tt(){R=null,X=null}async function*nt(e,t,n,a,o){if(!await _(n)){yield{kind:"end",text:`未连接到后端（${n.apiBase}）。请先启动 FastAPI 后端并在 backend/.env 配置 API key。`,step:1};return}yield*st(e,t,n.apiBase,a,o)}async function*st(e,t,n,a,o){const s=await fetch(`${n}/api/run`,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({input:e,model:t,thread_id:a}),...o?{signal:o}:{}});if(!s.ok||!s.body)throw new Error(`后端返回 ${s.status}`);const c=s.body.getReader(),f=new TextDecoder;let b="";for(;;){const{done:m,value:v}=await c.read();if(m)break;b+=f.decode(v,{stream:!0});const k=b.split(`

`);b=k.pop()??"";for(const h of k){const l=h.replace(/^data:\s*/,"").trim();if(l)try{yield JSON.parse(l)}catch{}}}}async function F(e,t){const n=await fetch(e,t);if(!n.ok){const a=await n.text().catch(()=>"");throw new Error(`后端返回 ${n.status}${a?`：${a.slice(0,160)}`:""}`)}return await n.json()}async function de(e){return(await F(`${e.apiBase}/api/sessions`)).sessions??[]}async function ue(e,t,n){return(await F(`${e.apiBase}/api/sessions`,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(n?{title:t,id:n}:{title:t})})).session}async function at(e,t){return F(`${e.apiBase}/api/sessions/${encodeURIComponent(t)}`)}async function lt(e,t,n){n.length&&await F(`${e.apiBase}/api/sessions/${encodeURIComponent(t)}/events`,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({events:n})})}async function ot(e,t,n){await F(`${e.apiBase}/api/sessions/${encodeURIComponent(t)}`,{method:"PATCH",headers:{"Content-Type":"application/json"},body:JSON.stringify({title:n})})}async function it(e,t){await F(`${e.apiBase}/api/sessions/${encodeURIComponent(t)}`,{method:"DELETE"})}const ye="plexus.settings",$e="plexus.ui.v1";function rt(){try{const e=localStorage.getItem($e);if(e)return{sidebarCollapsed:!1,...JSON.parse(e)}}catch{}return{sidebarCollapsed:!1}}function ct(e){try{localStorage.setItem($e,JSON.stringify(e))}catch{}}function dt(e){var le;let t=ut(),n=t.defaultModel;const a=Pe();let o=(a==null?void 0:a.records)??[],s=a&&a.sessions.length?a.sessions.map(u=>({...u,active:!1})):[{id:"s"+Date.now(),title:"Plexus Harness",active:!1,events:[]}];const c=a!=null&&a.activeId&&s.some(u=>u.id===a.activeId)?a.activeId:s[0].id;s.forEach(u=>{u.active=u.id===c});let f=!1,b=!1,m=null;pe(t.theme);const v=rt();e.classList.toggle("side-collapsed",v.sidebarCollapsed);const k=document.createElement("div");k.id="toast",e.appendChild(k);let h;function l(u){k.textContent=u,k.classList.add("show"),window.clearTimeout(h),h=window.setTimeout(()=>k.classList.remove("show"),2e3)}function d(){var y;Ie({activeId:((y=s.find($=>$.active))==null?void 0:y.id)??null,sessions:s.map($=>({id:$.id,title:$.title,at:$.at,events:$.events})),records:o})||l("本地存储写入失败（可能已满）：这次的内容没能保存")}let r,w="对话";function g(){var u;return((u=s.find(y=>y.active))==null?void 0:u.events)??[]}function M(){r.setStats(Ze(Qe(g())))}function N(){var y;if(w!=="轨迹")return;(y=s.find($=>$.active))==null||y.title;const u=r.trajectoryHost;u.innerHTML="",u.appendChild(Ye(g(),{}))}const p={onModelChange:u=>{n=u,l(`已选择模型：${u}`)},onModeChange:u=>l(`已选择模式：${u}`),onPermChange:u=>l(`已选择权限：${u}`),onAdd:()=>l("新增工具面板（演示）"),onCommand:E,onStop:()=>{b=!0,f=!1,m==null||m.abort(),l("已停止本轮")},onExport:A,onBuild:j,onTabChange:u=>{w=u,N()}},{el:i,controls:S}=Fe(p);r=S;function E(u){switch(u){case"plan":l("已生成构建计划：解析 → 编排 → 沙箱执行 → 自检");break;case"model":l(`当前模型：${n}（在设置中配置）`);break;case"permission":l(`当前权限：${t.defaultPerm}`);break;case"compact":l("历史上下文已压缩");break;case"export":A();break;case"feedback":l("反馈已提交");break;case"goal":l("目标已记录到本次会话");break;case"help":l("命令：/plan /model /permission /compact /export /goal /feedback");break;default:l(`命令 /${u}`)}r.clearInput()}async function j(u,y){const $=u.trim();if(!$){l("请先描述要构建的内容"),r.input.focus();return}if(f)return;const x={id:`r${Date.now()}`,input:$,model:n,status:"running",events:[],at:Date.now()};o.push(x),f=!0,b=!1,r.setBusy(!0),r.console.setRunning(!0);let H=s.find(q=>q.active);H||(H={id:"s"+Date.now(),title:"Plexus Harness",at:Date.now(),active:!0,events:[]},s.forEach(q=>{q.active=!1}),s.push(H),B());const U={kind:"user",text:$,step:0,time:Date.now()};r.console.append(U),x.events.push(U),H.events.push(U),M(),d(),m=new AbortController;const C=m.signal;let P=!1;try{for await(const q of nt($,n,t,H.id,C)){if(b){x.status="stopped";break}const V=q.time===void 0?{...q,time:Date.now()}:q;r.console.append(V),x.events.push(V),H.events.push(V),M(),V.kind==="end"&&(P=!0,x.status="done")}}catch(q){if(b||(q==null?void 0:q.name)==="AbortError")x.status="stopped";else{x.status="error";const Z={kind:"error",text:`运行出错：${String(q)}`,time:Date.now()};r.console.append(Z),x.events.push(Z),H.events.push(Z)}}if(!P&&!b){const q={kind:"end",text:"",detail:"本轮没有收到结束信号（连接中断或服务端重启），已在本地收尾",time:Date.now()};r.console.append(q),x.events.push(q),H.events.push(q),x.status="stopped",l("本轮被中断：没收到结束信号")}m=null,f=!1,r.setBusy(!1),r.console.setRunning(!1),d(),N()}function A(){if(!o.length){l("暂无记录可导出");return}const u=new Blob([JSON.stringify(o,null,2)],{type:"application/json"}),y=URL.createObjectURL(u),$=document.createElement("a");$.href=y,$.download=`plexus-records-${Date.now()}.json`,$.click(),URL.revokeObjectURL(y),l("已导出运行轨迹 JSON")}function D(){var u;r.setSessionTitle(((u=s.find(y=>y.active))==null?void 0:u.title)??"新会话")}function B(){D(),M(),N(),e.querySelectorAll(".side").forEach(y=>y.remove());const u=ie(s,ae,{collapsed:v.sidebarCollapsed});e.insertBefore(u,e.firstChild)}function z(){v.sidebarCollapsed=!v.sidebarCollapsed,e.classList.toggle("side-collapsed",v.sidebarCollapsed),ct(v),B()}async function se(u){s.forEach($=>$.active=$.id===u),B(),r.console.clear();const y=s.find($=>$.active);if(y){if(await _(t))try{const $=await at(t,u);y.title=$.header.title,y.at=$.header.createdAt,y.events=$.events,$.repaired&&l("上次这个会话是中断的，已在日志里补上收尾")}catch($){l(`读取服务端会话失败，先显示本地缓存：${String($)}`)}y.events.forEach($=>r.console.append($)),B(),d()}}async function we(u){let y="s"+Date.now(),$=Date.now();if(await _(t))try{const x=await ue(t,u);y=x.id,$=x.createdAt}catch(x){l(`服务端建会话失败，先存本地：${String(x)}`)}s.forEach(x=>x.active=!1),s.push({id:y,title:u,at:$,active:!0,events:[]}),r.console.clear(),r.clearInput(),B(),d(),l(`已新建会话「${u}」`)}function xe(u){const y=s.find(x=>x.id===u);if(!y)return;const $=y.title;fe({title:"重命名会话",sub:"改一个更好认的昵称。",confirmLabel:"保存",defaultValue:$,taken:x=>s.some(H=>H.id!==u&&H.title===x),onConfirm:x=>{y.title=x,B(),d(),l(`已改名为「${x}」`),(async()=>{if(await _(t))try{await ot(t,u,x)}catch(H){l(`服务端改名失败：${String(H)}`)}})()}})}function Se(u){const y=s.find($=>$.id===u);y&&De({title:"删除会话",message:`确定删除「${y.title}」吗？它的对话日志会一起删掉，无法恢复。`,confirmLabel:"删除",danger:!0,onConfirm:()=>{var $;s=s.filter(x=>x.id!==u),s.length?s.some(x=>x.active)||(s[0].active=!0):s=[{id:"s"+Date.now(),title:"Plexus Harness",active:!0,events:[]}],r.console.clear(),($=s.find(x=>x.active))==null||$.events.forEach(x=>r.console.append(x)),B(),d(),l(`已删除「${y.title}」`),(async()=>{if(await _(t))try{await it(t,u)}catch(x){l(`服务端删除失败：${String(x)}`)}})()}})}async function Me(){var u;if(await _(t)){if(et()){l("后端是旧版本：请重启 backend（python -m plexus.server）后刷新，耗时统计才准");return}try{const y=await de(t),$=new Set(y.map(C=>C.id));for(const C of s)if(!($.has(C.id)||!C.events.length))try{await ue(t,C.title,C.id),await lt(t,C.id,C.events)}catch(P){l(`会话「${C.title}」迁移失败：${String(P)}`)}const x=(await de(t)).map(C=>{const P=s.find(q=>q.id===C.id);return{id:C.id,title:C.title,at:C.createdAt,active:!1,events:(P==null?void 0:P.events)??[]}});for(const C of s)!x.some(P=>P.id===C.id)&&C.events.length&&x.push(C);x.length||x.push({id:"s"+Date.now(),title:"Plexus Harness",at:Date.now(),active:!0,events:[]});const H=(u=s.find(C=>C.active))==null?void 0:u.id,U=!a&&y.length||!H||!x.some(C=>C.id===H)?x[0].id:H;s=x,await se(U)}catch(y){l(`会话同步失败：${String(y)}`)}}}const ae={onToggleSidebar:()=>z(),onNewSession:()=>{Be({taken:u=>s.some(y=>y.title===u),onConfirm:u=>{we(u)}})},onSelectSession:u=>{se(u)},onRenameSession:u=>xe(u),onDeleteSession:u=>Se(u),onAction:u=>{u==="设置"?G("settings"):u==="记录"?G("records"):l(u==="搜索"?"搜索会话（演示）":`${u}（演示）`)}},Ee=ie(s,ae,{collapsed:v.sidebarCollapsed});D(),M();const K=document.createElement("main");K.className="workspace";function G(u){K.querySelectorAll(":scope > .view-host").forEach($=>$.remove());const y=document.createElement("div");y.className="view-host",u==="build"?y.appendChild(i):u==="records"?y.appendChild(Ue(o)):y.appendChild(ze(t,{onSave:$=>{t=$,pt($),pe($.theme),tt(),l("设置已保存"),G("build")}})),K.appendChild(y)}G("build");let Q=0;s.forEach(u=>{const y=u.events[u.events.length-1];y&&y.kind!=="end"&&(u.events.push({kind:"end",text:"",step:y.step??0,time:Date.now()}),Q+=1)}),o.forEach(u=>{u.status==="running"&&(u.status="stopped")}),(le=s.find(u=>u.active))==null||le.events.forEach(u=>r.console.append(u)),Q>0&&(d(),l(`已恢复 ${Q} 个未结束的会话`)),Me(),e.appendChild(Ee),e.appendChild(K)}function ut(){try{const e=localStorage.getItem(ye);if(e)return{...re,...JSON.parse(e)}}catch{}return{...re}}function pt(e){localStorage.setItem(ye,JSON.stringify(e))}function pe(e){document.body.setAttribute("data-theme",e)}const ke=document.getElementById("app");if(!ke)throw new Error("缺少 #app 挂载点");dt(ke);
