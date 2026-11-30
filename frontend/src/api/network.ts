export async function fetchWorkspace(url: string, options?: RequestInit): Promise<Response> {
  try {
    return await fetch(url, options);
  } catch (error) {
    if (options?.signal?.aborted) throw error;
    throw new Error('暂时无法连接服务，请检查网络后重试。');
  }
}
