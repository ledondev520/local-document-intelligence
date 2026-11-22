'use strict';
const form=document.getElementById('login-form');
if(form){
 const setup=new URLSearchParams(location.hash.slice(1)).get('setup');
 history.replaceState(null,'',location.pathname);
 const password=document.getElementById('password'),repeat=document.getElementById('repeat'),message=document.getElementById('message'),submit=document.getElementById('submit');
 if(setup){document.getElementById('heading').textContent='Dein LDI-Passwort festlegen.';document.getElementById('intro').textContent='Wähle mindestens 12 Zeichen. Das Passwort schützt auch die lokale Administration.';document.getElementById('confirmation').hidden=false;password.autocomplete='new-password';password.minLength=12;repeat.required=true;submit.textContent='Passwort speichern und anmelden';}
 form.onsubmit=async event=>{event.preventDefault();if(setup&&password.value!==repeat.value){message.textContent='Die Passwörter stimmen nicht überein.';return}submit.disabled=true;try{const response=await fetch('/auth/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({password:password.value,...(setup?{setup}:{})})});if(!response.ok)throw Error(response.status===429?'Zu viele Versuche. Bitte fünf Minuten warten.':response.status===422?'Bitte ein Passwort mit mindestens 12 Zeichen verwenden.':'Anmeldung fehlgeschlagen. Passwort bzw. Einrichtungslink prüfen.');sessionStorage.removeItem('ldi-review-session');sessionStorage.removeItem('ldi-admin-session');location.replace('/');}catch(error){message.textContent=error.message}finally{submit.disabled=false}};
}else{
 const header=document.querySelector('header');const title=header?.querySelector(':scope > div')||header;let nav=null;if(title){title.classList.add('app-title-row');nav=title.querySelector('.title-actions');if(!nav){nav=document.createElement('div');nav.className='title-actions';title.append(nav)}}
 if(nav){const button=document.createElement('button');button.type='button';button.id='logout-button';button.textContent='Abmelden';button.onclick=async()=>{const r=await fetch('/auth/logout',{method:'POST'});if(r.ok){sessionStorage.removeItem('ldi-review-session');sessionStorage.removeItem('ldi-admin-session');location.assign('/login')}};nav.append(button)}
}
