import { contextBridge, ipcRenderer } from "electron";

const apiAuth = (ipcRenderer.sendSync("get_api_auth") as { apiBaseUrl?: string; apiToken?: string } | null) ?? {};
const apiBaseUrl = String(apiAuth.apiBaseUrl ?? "");
const apiToken = String(apiAuth.apiToken ?? "");

const bridge = {
  apiBaseUrl,
  apiToken,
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
  on_backend_ready: (cb: (auth: { apiBaseUrl: string; apiToken: string }) => void) => {
    const listener = (_event: Electron.IpcRendererEvent, auth: { apiBaseUrl: string; apiToken: string }) => cb(auth);
    ipcRenderer.on("backend_ready", listener);
    return () => ipcRenderer.removeListener("backend_ready", listener);
  },
};

contextBridge.exposeInMainWorld("electronDesktop", bridge);
