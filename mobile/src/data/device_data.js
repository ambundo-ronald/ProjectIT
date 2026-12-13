/**
 * What this phone or browser keeps for the person signed in: the offline copies of their jobs, changes waiting to
 * be sent, the customer app's queued logs, cached photos and the push subscription. A shared or lost phone must not
 * show one person's data to the next, or send one person's queued changes under another's name.
 */
import { offline, closeOfflineDb } from './offline'

const OWNER = 'techy_offline_owner'
const PLANT_QUEUE = 'techy_plant_queue'
const PHOTO_CACHE = 'techy-photos-v1' // public/sw.js

/** Forget everything this app keeps on the device for the person who was signed in. */
export async function forgetDevice() {
  await closeOfflineDb()
  await new Promise((resolve) => {
    try {
      const req = indexedDB.deleteDatabase('techy-offline')
      req.onsuccess = req.onerror = req.onblocked = () => resolve()
    } catch (e) {
      resolve()
    }
  })
  try {
    localStorage.removeItem(PLANT_QUEUE)
    localStorage.removeItem(OWNER)
  } catch (e) {
    /* storage blocked */
  }
  try {
    const { waiting } = await import('./plant')
    waiting.items.splice(0)
  } catch (e) {
    /* the customer app was never opened */
  }
  try {
    if (globalThis.caches) await caches.delete(PHOTO_CACHE)
  } catch (e) {
    /* no cache storage */
  }
}

/** After signing in: if this device last held someone else's data, forget it before showing anything. */
export async function claimDevice(user) {
  if (!user) return
  let owner = null
  try {
    owner = localStorage.getItem(OWNER)
  } catch (e) {
    /* storage blocked */
  }
  if (owner && owner !== user) await forgetDevice()
  try {
    localStorage.setItem(OWNER, user)
  } catch (e) {
    /* storage blocked */
  }
}

/** Sign out from a button: warn when changes are still waiting to be sent, stop push, then sign out. */
export async function signOutHere(logout) {
  if (offline.pending > 0 && !window.confirm(`${offline.pending} change(s) made offline have not been sent yet. `
      + 'Signing out deletes them from this phone. Sign out anyway?')) return
  try {
    const { disablePush } = await import('./push')
    await disablePush()
  } catch (e) {
    /* offline: the server drops the subscription when it stops working */
  }
  await logout.submit()
}
