"""The change inbox: one ranked list of what changed that matters to this user, with the actions to clear it.

Sources: belief moves and kill facts on the user's (and house) theses, verdict changes on claims those theses cite,
unpriced read-across onto held names or thesis names, alert hits, new house theses, resolutions due, and revisions
waiting for approval.

score = relevance x magnitude x recency x feedback
  magnitude  belief moves 15 + 600 x |Δp|; kill facts 60 / 40; unpriced gaps 2500 x |gap| (max 60)
  relevance  3.0 the item hits one of the user's assumptions (a pillar or kill fact on their thesis)
             2.0-2.8 it hits a position (scaled by the position's share of the book)
             1.5 a house thesis or a thesis name; 1.0 a watchlist name; 0.6 otherwise
  recency    exp(-age_days / 7)
  feedback   (1 + done) / (1 + dismissed) for that kind, from this user's own actions, in [0.5, 1.5]

Actions: done, dismiss (never shown again), snooze (back after `until`), correct (wrong company -> review queue;
not about this assumption -> the belief move is disputed and reversed; wrong link -> the link leaves paths and the
X-ray until reviewed). Explain opens the evidence path."""
