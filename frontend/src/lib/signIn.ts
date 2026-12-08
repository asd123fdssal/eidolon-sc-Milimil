// Signing in with Google or GitHub happens by navigating to the backend, which sends the
// browser to the provider and back; when it cannot sign the browser in, it comes back
// to the sign-in page with `?error=<reason>`. Linking another identity goes the same
// way, back to the settings page. An invite link (GLOSSARY.md「邀请链接」) opens the sign-in
// page with `?invite=<code>`, which goes along to the backend for a new user to sign up with.

export type Provider = "github" | "google";

export const PROVIDER_LABELS: Record<Provider, string> = { github: "GitHub", google: "Google" };

/** Where the browser goes to sign in with `provider`, through the invite link with the code `invite` if given. */
export function signInUrl(provider: Provider, invite?: string | null): string {
  const start = `/api/auth/${provider}/start`;
  return invite ? `${start}?${new URLSearchParams({ invite })}` : start;
}

/** Where the browser goes to link the user's identity at `provider`. */
export function linkUrl(provider: Provider): string {
  return `/api/auth/${provider}/start?link=1`;
}

const REASONS: Record<string, string> = {
  too_new: "가입한 지 1년 이상 된 GitHub 계정으로 로그인해 주세요.",
  email_unverified: "Google 계정의 이메일 인증을 마친 뒤 로그인해 주세요.",
  banned: "이용이 정지된 계정이에요.",
  not_invited: "가입하려면 초대가 필요해요. 운영자에게 초대 링크를 요청해 주세요.",
  invite_invalid: "초대 링크가 만료됐어요. 운영자에게 새 링크를 요청해 주세요.",
  state: "로그인 요청이 만료됐어요. 다시 로그인해 주세요.",
  cancelled: "로그인을 취소했어요.",
  provider: "로그인 서비스에서 계정을 확인할 수 없어요. 잠시 후 다시 시도해 주세요.",
  taken: "이미 다른 사용자에게 연결된 계정이에요. 여기에 연결하려면 먼저 그 계정으로 로그인해 기존 사용자 데이터를 모두 삭제해야 해요.",
  already_linked: "같은 로그인 방식으로 연결한 계정이 있어요. 먼저 기존 계정의 연결을 해제해 주세요.",
};

/** What leads to how to reach the deployer, for the reasons that come with it. */
const CONTACT_LEADS: Record<string, string> = {
  banned: "문의처: ",
  not_invited: "운영자 연락처: ",
  invite_invalid: "운영자 연락처: ",
};

/** What to tell the user about the reason the backend gave for not signing them in; a
 * banned user, and one who needs an invite link, is also told how to reach the deployer,
 * if the deployer says how. */
export function signInFailure(reason: string | null, contact?: string | null): string | null {
  if (!reason) return null;
  const said = REASONS[reason] ?? "로그인하지 못했어요. 다시 시도해 주세요.";
  const lead = CONTACT_LEADS[reason];
  return lead && contact ? `${said} ${lead}${contact}` : said;
}
