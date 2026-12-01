export function stripIndex(text: string): string {
  return text.includes('\n') ? text : text.replace(/^\s*\d{1,2}\s*[.、．](?!\d)\s*/, '');
}
