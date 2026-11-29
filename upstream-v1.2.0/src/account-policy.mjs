import path from 'node:path';

export function accountContext(local,id=''){
  if(id)throw Error('微信仅支持本机用户自己的账号');
  const data=path.join(local,'data');
  return {
    directory:data,
    active(){return true;},
    persona(defaultPersona){return defaultPersona;},
    assertPersona(){},
    modelUser(user,persona){return user+'::'+persona;},
    memoryOwner(user){return user;}
  };
}
