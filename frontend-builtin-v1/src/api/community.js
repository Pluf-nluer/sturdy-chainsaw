// Copyright (C) 2026 rango-udi. SPDX-License-Identifier: AGPL-3.0-only
import { csrfToken } from "./client";

export async function community(path="", {method="GET", body}={}) {
  let response;
  const headers={};
  if(method!=="GET") {headers["Content-Type"]="application/json";headers["X-CSRFToken"]=await csrfToken();}
  try {response=await fetch("/api/community/"+path,{method,headers,credentials:"same-origin",cache:"no-store",...(body?{body:JSON.stringify(body)}:{})});}
  catch {throw new Error(method==="GET"?"We could not load the conversation. Please try again.":"We could not confirm your update. Refresh the conversation before trying again.");}
  const data=await response.json();
  if(!response.ok)throw new Error(data.message||"This conversation is currently unavailable.");
  return data;
}
