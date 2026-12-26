// The invitation is a URL fragment, so it stays out of HTTP access logs.
const panel=$('party'), join=$('groupButton')
let invite='',refreshGroup,groupBusy=false,revision=-1,groupVersion=0
const inviteURL=()=>location.origin+'/#group='+invite
function setInvite(value){
 invite=value
 history.replaceState(null,'',value?'#group='+value:location.pathname)
 join.textContent=value?'Open group basket →':'＋ Start a group order'
}
async function memoryCard(){
 try{
  const p=await api('preferences'),box=$('usual')
  box.replaceChildren()
  if(!p.label)return
  el('small',box,'Your usual · '+p.times+(p.times===1?' order':' orders'))
  el('strong',box,p.label)
  el('small',box,'Most ordered • '+p.favourite+' · '+p.cuisine)
  el('button',box,'Review my usual').onclick=()=>chat('my usual')
 }catch{}
}
function stopPolling(){
 clearInterval(refreshGroup)
 groupVersion++
}
panel.onclose=stopPolling
$('hideGroup').onclick=()=>panel.close()
$('editGuest').onclick=()=>{panel.close();openPanel(false)}
$('copyInvite').onclick=async()=>{
 try{await navigator.clipboard.writeText(inviteURL());$('groupMsg').textContent='Invite link copied.'}
 catch{$('inviteLink').hidden=false;$('inviteLink').value=inviteURL();$('inviteLink').select()}
}
function showParty(data){
 if(revision===data.revision)return
 revision=data.revision
 $('createGroup').hidden=true
 $('groupBody').hidden=false
 $('hostControls').hidden=!data.host
 $('copyInvite').hidden=!data.host
 $('editGuest').hidden=data.host
 $('groupTitle').textContent=data.restaurant
 $('groupSummary').textContent=data.city+' · '+data.open_hours+' · '+data.participants+' contributing · closes '+new Date(data.expires*1000).toLocaleTimeString([],{hour:'2-digit',minute:'2-digit'})
 $('guestInfo').textContent='Your profile · '+profile.diet+' · '+(profile.allergens.length?'Avoid '+profile.allergens.join(', '):'No allergies set')+' · '+money(profile.budget)+' limit'
 $('myShare').textContent='Your share '+money(data.subtotal)
 $('partyTotal').textContent=money(data.total)+' / '+money(data.budget)
 $('finishGroup').disabled=!data.items.length
 const basket=$('partyItems')
 basket.replaceChildren()
 if(!data.items.length)el('small',basket,'Choose a dish to get started.')
 for(const i of data.items){
  const line=el('div',basket,'','row')
  el('span',line,i.quantity+' × '+i.name);el('strong',line,money(i.amount))
 }
 const list=$('partyMenu'),offset=list.scrollTop
 list.replaceChildren()
 if(!data.menu.length)el('p',list,'No dishes match both profiles here.')
 for(const d of data.menu){
  const line=el('div',list,'','row dish')
  const description=el('div',line,'')
  el('strong',description,d.name)
  el('small',description,money(d.price)+' · '+d.veg_type+' · Spice '+d.spice_level+'/5')
  if(d.allergens.length)el('small',description,'Contains '+d.allergens.join(', '))
  const n=data.mine[d.id]||0
  const control=el('div',line,'','row portions')
  for(const delta of [-1,1]){
   if(delta===1)el('b',control,n)
   const button=el('button',control,delta===1?'+':'−')
   button.setAttribute('aria-label',(delta===1?'Add ':'Remove ')+d.name+' '+d.id)
   button.disabled=delta===-1?!n:(data.total+d.price>data.budget||data.subtotal+d.price>profile.budget||n>=99)
   button.onclick=()=>syncParty('change',{dish_id:d.id,delta})
  }
 }
 list.scrollTop=offset
}
async function syncParty(action='read',params={}){
 if(groupBusy)return
 groupBusy=true
 const existing=groupVersion
 try{
  const data=await api('group',{action,code:invite,...params})
  if(data.closed){
   setInvite('');panel.close()
   if(action==='finish')await chat('preview')
   else cart(await api('tools/view_cart',{}))
   return
  }
  if(action==='start')setInvite(data.code)
  if(existing!==groupVersion)return
  if(action!=='read'||$('groupMsg').textContent.startsWith('Connection'))$('groupMsg').textContent=''
  showParty(data)
 }catch(e){
  if(e.message.includes('closed or expired')){
   stopPolling();setInvite('');$('groupBody').hidden=true;$('copyInvite').hidden=true
  }
  $('groupMsg').textContent=action==='read'?'Connection · '+e.message:e.message
 }finally{groupBusy=false}
}
async function openGroup(){
 stopPolling();revision=-1
 $('groupTitle').textContent='Group order'
 for(const id of ['createGroup','groupBody','copyInvite','inviteLink'])$(id).hidden=true
 $('groupMsg').textContent=''
 panel.showModal()
 try{
  if(!invite){
   const data=await api('group/options')
   if(data.active)setInvite(data.active)
   else{
    $('createGroup').hidden=false
    const select=$('groupRestaurant')
    select.replaceChildren()
    for(const r of data.restaurants)select.add(new Option(r.name+' · '+r.cuisine+' · '+'₹'.repeat(r.price_band)+' · '+r.open_hours,r.id))
    $('groupBudget').value=Math.max(2000,profile.budget)
    $('beginGroup').disabled=!select.options.length
    if(!select.options.length)$('groupMsg').textContent='No eligible restaurants at your budget.'
   }
  }
  if(invite)await syncParty()
  if(panel.open)refreshGroup=setInterval(()=>{if(invite&&!document.hidden)syncParty()},3500)
 }catch(e){$('groupMsg').textContent=e.message}
}
$('beginGroup').onclick=()=>syncParty('start',{restaurant_id:$('groupRestaurant').value,budget:Number($('groupBudget').value)||null})
$('finishGroup').onclick=()=>syncParty('finish')
$('discardGroup').onclick=()=>{if(confirm('Close the invite and discard group changes? Your original basket will be restored.'))syncParty('close')}
join.onclick=openGroup
async function initGroups(){
 const code=new URLSearchParams(location.hash.slice(1)).get('group')
 if(code){setInvite(code);await openGroup()}
 else{
  const data=await api('group/options')
  if(data.active)setInvite(data.active)
 }
 join.disabled=false
}
window.addEventListener('hashchange',()=>{if(location.hash.startsWith('#group='))location.reload()})
