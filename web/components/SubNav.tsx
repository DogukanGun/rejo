/** Section pages now live in the masthead's second row (components/shell/Shell.tsx); pages still pass their group here. */
export function SubNav(_: { items: [string, string][] }) {
  return null;
}

export const THESES_NAV: [string, string][] = [["/theses", "Theses"], ["/ideas", "Idea engine"]];
export const CHAIN_NAV: [string, string][] = [["/supply-chain", "Graph"], ["/ripples", "Read-across"]];
export const TRUTH_NAV: [string, string][] = [["/truth", "Track record"], ["/review", "Review queue"]];
export const MARKET_NAV: [string, string][] = [["/market", "Market map"], ["/companies", "All companies"]];
