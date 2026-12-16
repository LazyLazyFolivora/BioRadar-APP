"use strict";

window.AppReleases = (() => {
  function upload(file, progress) {
    const credential = token;
    return new Promise((resolve,reject)=>{
      const xhr=new XMLHttpRequest();
      xhr.open('POST',apiRoot+'/app-updates/apks');
      xhr.setRequestHeader('Authorization','Bearer '+credential);
      xhr.setRequestHeader('Content-Type','application/vnd.android.package-archive');
      xhr.timeout=600000;
      xhr.upload.onprogress=event=>{if(event.lengthComputable)progress(Math.round(event.loaded/event.total*100));};
      xhr.onerror=()=>reject(Error('上传连接失败，请重试'));
      xhr.ontimeout=()=>reject(Error('上传超时，请重试'));
      xhr.onload=()=>{
        let result=null;
        try{
          result=JSON.parse(xhr.responseText);
        }catch(_){/* Proxy errors are commonly HTML, not JSON. */}
        if(xhr.status<200||xhr.status>=300){
          const message=result&&typeof result==='object'&&(result.message||result.detail);
          if(message){reject(Error(message));return;}
          if(xhr.status===413){
            reject(Error('安装包超过网关上传限制（HTTP 413），请管理员检查 Nginx 的 client_max_body_size 配置。'));
            return;
          }
          reject(Error(`上传请求失败（HTTP ${xhr.status}），代理未返回有效详情，请检查网关配置。`));
          return;
        }
        if(!result||typeof result!=='object'){
          reject(Error('上传接口返回了非 JSON 响应，请检查上传代理配置。'));
          return;
        }
        if(!result.data){reject(Error('上传接口未返回安装包信息。'));return;}
        resolve(result.data);
      };
      xhr.send(file);
    });
  }
  return {async render(){
    const session=token,version=pageVersion;
    let data=await api('/app-updates');
    let apk=data.release, busy=false;
    const valid=()=>session===token&&version===pageVersion;
    const form=el('form',{class:'dashboard-form'});
    const status=el('p',{role:'status',class:'muted'},data.release?
      `当前${data.enabled?'已启用':'已停用'}：${data.release.version_name}（${data.release.version_code}）`:'尚未发布安卓版本');
    const file=el('input',{type:'file',accept:'.apk,application/vnd.android.package-archive','aria-label':'选择 APK'});
    const code=el('input',{type:'number',min:1,max:2100000000,required:true,value:apk?.version_code||'','aria-label':'versionCode'});
    const name=el('input',{maxlength:80,required:true,value:apk?.version_name||'','aria-label':'版本名称'});
    const notes=el('textarea',{maxlength:4000,rows:5,value:apk?.notes||'',placeholder:'填写本版新增功能、改进或修复','aria-label':'更新说明','aria-describedby':'app-release-notes-hint'});
    const enabled=el('input',{type:'checkbox',checked:data.enabled||!data.release,'aria-label':'启用更新提示'});
    const detail=el('p',{class:'muted'});
    const describe=()=>detail.textContent=apk?`已选择 ${apk.version_name} · ${(apk.size_bytes/1024/1024).toFixed(1)} MB · SHA-256 ${apk.sha256}`:'先选择 APK 并上传，系统会自动识别安装包中的版本号。';
    describe();
    const lock=value=>{busy=value;form.querySelectorAll('input,textarea,button').forEach(n=>n.disabled=value);};
    const send=button('上传 APK',async()=>{
      if(busy)return;
      if(!file.files[0])throw Error('请先选择 APK');
      if(file.files[0].size>data.max_apk_bytes)throw Error(`APK 不能超过 ${data.max_apk_bytes/1024/1024} MB`);
      lock(true);
      try{
        const result=await upload(file.files[0],n=>{if(valid())status.textContent=`正在上传 ${n}%${n===100?'，正在校验安装包…':''}`;});
        if(!valid())return;
        if(apk && apk.sha256!==result.sha256)notes.value=result.sha256===data.release?.sha256?data.release.notes:'';
        apk=result;code.value=apk.version_code;name.value=apk.version_name;describe();
        status.textContent='上传完成，尚未发布。填写本版更新说明后点击保存发布。';
      }finally{if(valid())lock(false);}
    });
    const save=el('button',{type:'submit',class:'primary'},'保存发布');
    form.onsubmit=async event=>{
      event.preventDefault();if(busy)return;
      if(!apk){toast('请先上传 APK',true);return;}
      lock(true);
      try{
        const result=await api('/app-updates',{method:'PUT',body:json({expected_revision:data.revision,
          enabled:enabled.checked,apk_sha256:apk.sha256,version_code:Number(code.value),version_name:name.value.trim(),notes:notes.value})});
        if(!valid())return;
        data=result;apk=result.release;describe();
        status.textContent=`${result.enabled?'已发布':'已停用更新提示'}：${apk.version_name}（${apk.version_code}）`;
        toast(result.enabled?'版本已发布，旧版客户端将在下次检查时收到更新提示。':'已停用更新提示。');
      }catch(error){if(valid())toast(error.message,true);}
      finally{if(valid())lock(false);}
    };
    form.append(status,el('label',{},'安装包',file),send,detail,
      el('label',{},'versionCode（整数，升级时递增）',code),el('label',{},'版本名称，例如 1.8.0',name),
      el('label',{},'更新说明',notes),
      el('p',{class:'muted',id:'app-release-notes-hint'},'请在上传 APK 后填写。说明可留空，发布后会显示在安卓更新弹窗中。'),
      el('label',{},enabled,'启用更新提示'),
      el('p',{class:'muted'},'上传包需与已安装版本使用相同签名。版本号必须与 APK 内部一致，旧版本不会覆盖用户的新版本。安装需用户在安卓系统中确认。'),save);
    return panel('安卓版本发布','先上传完整 APK，再发布版本信息；仅上传不会触发用户更新。',form);
  }};
})();
