/** Same rule as the server: 6-128 characters, letters / digits / symbols like - _ . : ? ! (no spaces), at least one letter or digit. */
const OK = /^[\p{L}\p{N}_!"#$%&'()*+,\-./:;<=>?@[\\\]^`{|}~]+$/u;
export function passwordProblem(pw: string): boolean {
  return pw.length < 6 || pw.length > 128 || !OK.test(pw) || !/[\p{L}\p{N}]/u.test(pw);
}
export const PASSWORD_RULE = 'Password: at least 6 characters - letters, digits and symbols like - _ . : ? ! (no spaces).';
export const EMAIL_OK = (v: string) => /^[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}$/.test(v.trim());
