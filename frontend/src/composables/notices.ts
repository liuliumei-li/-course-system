import {computed,ref} from 'vue'
import {http} from '@/api/client'
import {currentUser} from './auth'

export interface Notice {
  id:number
  course_id:number
  course:string
  title:string
  label:string
  event:string
  deadline:string
  unread:boolean
}
export const notices=ref<Notice[]>([])
export const unread=computed(()=>notices.value.filter(n=>n.unread))
export const noticeError=ref(false)
export function countFor(id:number){
  return unread.value.filter(n=>n.course_id===id).length
}
let generation=0
export function clearNotices(){
  generation++
  notices.value=[]
  noticeError.value=false
}
export async function refreshNotices(read:Notice[]=[]){
  const uid=currentUser()?.id
  if(!uid)return
  const seq=++generation
  try{
    const {data}=read.length
      ?await http.post<Notice[]>('/notifications/read',read.map(({id,event})=>({id,event})))
      :await http.get<Notice[]>('/notifications',{timeout:10000})
    if(seq===generation&&uid===currentUser()?.id){
      notices.value=data
      noticeError.value=false
    }
  }catch{
    if(seq===generation)noticeError.value=true
  }
}
