// Copyright (C) 2026 rango-udi. SPDX-License-Identifier: AGPL-3.0-only
import {csrfToken} from './client';
async function request(path,body){
 const headers={};if(body){headers['Content-Type']='application/json';headers['X-CSRFToken']=await csrfToken();}
 let response;try{response=await fetch(path,{method:body?'POST':'GET',headers,credentials:'same-origin',cache:'no-store',...(body?{body:JSON.stringify(body)}:{})});}
 catch{throw new Error(body?'We could not confirm your review. Check this purchase before trying again.':'Reviews are temporarily unavailable.');}
 const data=await response.json();if(!response.ok)throw new Error(data.message||'Your review could not be completed.');return data;
}
export const productReviews=(productId,page=1)=>request('/api/product-reviews/?'+new URLSearchParams({productId,page}));
export const eligibility=orderId=>request('/api/purchases/'+encodeURIComponent(orderId)+'/review-eligibility/');
export const publishReview=values=>request('/api/product-reviews/',values);
