import { contextBridge, ipcRenderer } from "electron";

type Auth = { apiBaseUrl: string; apiToken: string };
const norm = (r?: Partial<Auth> | null): Auth => ({ apiBaseUrl: String(r?.apiBaseUrl ?? ""), apiToken: String(r?.apiToken ?? "") });
let latestAuth = norm(ipcRenderer.sendSync("get_api_auth") as Partial<Auth> | null);
ipcRenderer.on("backend_ready", (_e: Electron.IpcRendererEvent, a: Auth) => { if (a?.apiBaseUrl) latestAuth = norm(a); });

const bridge = {
  apiBaseUrl: latestAuth.apiBaseUrl,
  apiToken: latestAuth.apiToken,
  is_desktop: () => ipcRenderer.invoke("is_desktop"),
  window_minimize: () => ipcRenderer.invoke("window_minimize"),
  window_toggle_maximize: () => ipcRenderer.invoke("window_toggle_maximize"),
  window_get_state: () => ipcRenderer.invoke("window_get_state"),
  window_set_on_top: (onTop: boolean) => ipcRenderer.invoke("window_set_on_top", onTop),
  window_hide_to_tray: () => ipcRenderer.invoke("window_hide_to_tray"),
  window_close: () => ipcRenderer.invoke("window_close"),
  open_tool_window: (key: string, targetPath: string, title: string, width?: number, height?: number, onTop?: boolean) =>
    ipcRenderer.invoke("open_tool_window", key, targetPath, title, width, height, onTop),
  set_tool_on_top: (key: string, onTop: boolean) => ipcRenderer.invoke("set_tool_on_top", key, onTop),
  get_tool_on_top: (key: string) => ipcRenderer.invoke("get_tool_on_top", key),
  close_tool_window: (key: string) => ipcRenderer.invoke("close_tool_window", key),
  current_window_minimize: () => ipcRenderer.invoke("current_window_minimize"),
  current_window_toggle_maximize: () => ipcRenderer.invoke("current_window_toggle_maximize"),
  current_window_get_state: () => ipcRenderer.invoke("current_window_get_state"),
  current_window_set_on_top: (onTop: boolean) => ipcRenderer.invoke("current_window_set_on_top", onTop),
  current_window_close: () => ipcRenderer.invoke("current_window_close"),
  open_external_url: (url: string) => ipcRenderer.invoke("open_external_url", url),
  open_path_in_explorer: (targetPath: string) => ipcRenderer.invoke("open_path_in_explorer", targetPath),
  read_clipboard: () => ipcRenderer.invoke("read_clipboard"),
  write_clipboard: (text: string) => ipcRenderer.invoke("write_clipboard", text),
  set_appraisal_hotkey: (hotkey: string) => ipcRenderer.invoke("set_appraisal_hotkey", hotkey),
  get_appraisal_hotkey_status: () => ipcRenderer.invoke("get_appraisal_hotkey_status"),
  emit_window_event: (channel: string, payload: unknown) => ipcRenderer.send("window_bus_emit", channel, payload),
  get_open_tool_windows: () => (ipcRenderer.sendSync("get_open_tool_windows") as string[]) ?? [],
  on_window_event: (cb: (ev: { channel: string; payload: unknown }) => void) => {
    const fn = (_e: Electron.IpcRendererEvent, ev: { channel: string; payload: unknown }) => cb(ev);
    ipcRenderer.on("window_bus_event", fn);
    return () => ipcRenderer.removeListener("window_bus_event", fn);
  },
  on_backend_ready: (cb: (auth: Auth) => void) => {
    const fn = (_e: Electron.IpcRendererEvent, a: Auth) => cb(a);
    ipcRenderer.on("backend_ready", fn);
    const cur = latestAuth.apiBaseUrl ? latestAuth : (latestAuth = norm(ipcRenderer.sendSync("get_api_auth") as Partial<Auth> | null));
    if (cur.apiBaseUrl) queueMicrotask(() => cb(cur));
    return () => ipcRenderer.removeListener("backend_ready", fn);
  },
};

contextBridge.exposeInMainWorld("electronDesktop", bridge);
