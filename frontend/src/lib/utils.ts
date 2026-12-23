export function repoSlug(url: string): string {
  return url
    .replace("https://github.com/", "")
    .replace("http://github.com/", "");
}
