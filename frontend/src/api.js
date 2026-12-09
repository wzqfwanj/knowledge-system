/**
 * 接口封装：全部走相对路径，保证站点部署在 / 或 /know/ 这类子路径下都能用。
 */

const API = "./api";

async function request(path, options = {}) {
  let response;
  try {
    response = await fetch(API + path, options);
  } catch {
    throw new Error("网络异常，请检查连接后重试。");
  }
  let data = {};
  try {
    data = await response.json();
  } catch {
    data = {};
  }
  if (!response.ok) {
    throw new Error(data.error || `请求失败（HTTP ${response.status}）`);
  }
  return data;
}

export function fetchTree() {
  return request("/tree");
}

export function fetchNode(id) {
  return request(`/node/${id}`);
}

export function removeNode(id) {
  return request(`/node/${id}`, { method: "DELETE" });
}

/** 后端存的 "uploads/xxx.png" → 页面相对地址 "./uploads/xxx.png" */
export function imageUrl(path) {
  return path ? `./${path}` : "";
}
