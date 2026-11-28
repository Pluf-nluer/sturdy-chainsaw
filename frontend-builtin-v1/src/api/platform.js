// Copyright (C) 2026 rango-udi. SPDX-License-Identifier: AGPL-3.0-only
export async function platformConfiguration() {
  const response=await fetch('/api/platform/',{credentials:'same-origin',cache:'no-store'});
  if(!response.ok)throw new Error('Platform settings are unavailable.');
  return response.json();
}
export async function myFuzcakeWallet() {
  const response=await fetch('/api/fuzcake/wallet/',{credentials:'same-origin',cache:'no-store'});
  const data=await response.json();
  if(!response.ok)throw new Error(data.message||'Your wallet is currently unavailable.');
  return data;
}
