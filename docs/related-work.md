# Related work

This document places the two models of the DSS (the Pay LP and the Plan LP) next to the payout programs of existing platforms and next to research on fair exposure in ranking. Each component of the models has a counterpart in practice; the combination into one optimization model is the design of this project.

## 1. Platform payout programs

| Platform or program | Mechanism | Relation to this DSS |
| --- | --- | --- |
| YouTube Shorts revenue sharing | Ad revenue of the Shorts Feed is pooled each month into a Creator Pool. Each creator is allocated a share of the pool equal to the creator's share of eligible engaged views, and keeps 45% of that allocation. | A fixed pool divided by views, comparable to the merit part of pay (Σ_c r_c · v_ic). The program has no floor and no rate stability. |
| TikTok Creator Fund (2020 to 2023) | A fixed fund of 200 million USD for the United States. TikTok did not publish how the fund was divided among creators. | The same fixed-fund setting as the Pay LP. Without floors or stable rates, the pay per view reported by creators varied from month to month. |
| TikTok Creator Rewards Program (2024) | Pays per 1,000 qualified views (more than 5 seconds, from the For You feed), with a rate adjusted by originality, play duration, search value and engagement. | Comparable to the qualified-view definition and to the engagement bonus. Details are known only from third-party guides. |
| Spotify | Pro-rata "streamshare": an artist's streams divided by all streams in a market, applied to that market's royalty pool. | A pool divided by share of consumption, as in the merit part of pay. |
| Deezer artist-centric model (2023) | Double weight for "professional artists" (at least 1,000 streams per month from at least 500 listeners) and for streams that listeners actively chose. | A weighting of consumption by quality, comparable to the engagement bonus that turns net views into weighted views v_ic. |

None of these programs publishes an optimization model. The use of a linear program to set the rate per category each month, under a budget equality, floors for protected creators and a limit on the change of rates, is specific to this project.

## 2. Fairness of exposure in rankings (Singh and Joachims, 2018)

### 2.1 Problem

A ranking system (search, recommendation, a feed) orders items, and the position of an item determines how often users see it. Users tend to look at the first few positions only, so the attention an item receives, called its **exposure**, falls quickly with its position.

When items are ordered by relevance alone, a small difference in relevance can become a large difference in exposure. If group A has a relevance of 0.51 and group B a relevance of 0.49, ordering by relevance places A above B every time; A then receives almost all of the exposure and B almost none, although the two groups differ by 2% in quality. For the producers of the items (sellers, job candidates, creators), exposure determines income and opportunity, so this outcome is considered unfair.

### 2.2 Method

The paper defines fairness as a property of how exposure is allocated and enforces it with a linear program:

1. **Probabilistic ranking.** The system does not return one fixed order. It decides a matrix P, where P[i][j] is the probability that item i is shown at position j, and samples an order from P at each display.
2. **Exposure is linear in P.** The expected exposure of item i is Σ_j P[i][j] · v_j, where v_j is the attention weight of position j (largest at the top, decreasing below).
3. **Fairness as linear constraints on exposure.** The paper gives several definitions:
   - *Demographic parity:* the groups receive the same average exposure.
   - *Disparate treatment:* exposure is proportional to relevance, so a group that is twice as relevant receives twice the exposure and no more.
   - *Disparate impact:* the outcome (for example, the expected clicks) is proportional to relevance.
4. **Linear program.** The objective maximizes the expected utility for users; the constraints are the chosen fairness definition and the conditions that make P a valid probability matrix. Both are linear in P. The optimal P is then decomposed into a set of concrete orders from which the system samples.

The trade-off between user utility and fairness is therefore explicit: the utility lost by adding a fairness constraint is the cost of that constraint.

### 2.3 Relation to the Plan LP

| Singh and Joachims | This DSS |
| --- | --- |
| Exposure from the position in one ranking | Impressions in one month |
| Groups of items (for example, groups of sellers) | Creator segments NEW, T1, T2, T3 |
| Maximize expected user utility | Maximize total watch time |
| Fairness constraints on exposure | C2 (minimum NEW share s_new), C3 (band ψ_s to u_s around last month), C5 (minimum share σ_s of all traffic) |
| Linear program over P | Plan LP over x_s |

Both approaches treat traffic as a resource that must be allocated fairly, express fairness as linear constraints on that allocation, and measure the cost of fairness as the utility lost. The level of decision differs: the paper decides each ranking, position by position and item by item, while the Plan LP decides monthly totals per segment and leaves the allocation among individual videos to the recommender.

The *disparate treatment* definition suggests an alternative fairness rule for the Plan LP: the impressions of each tier proportional to the tier's watch time per impression, instead of the fixed floors ψ_s and σ_s. This alternative is not implemented.

The description of the method in §2.2 summarizes the paper; the title, authors, venue and abstract were verified against the arXiv page.

## Sources

- YouTube Help, [YouTube Shorts monetization policies](https://support.google.com/youtube/answer/12504220?hl=en)
- TikTok Newsroom, [Introducing the $200M TikTok Creator Fund](https://newsroom.tiktok.com/en-us/introducing-the-200-million-tiktok-creator-fund), and Variety, [TikTok announces $200 million fund to pay video creators](https://variety.com/2020/digital/news/tiktok-200-million-pay-video-creators-1234714616)
- Third-party guide, [TikTok Creator Rewards Program](https://tokconnect.com/guides/tiktok-creator-rewards-program/)
- Spotify Loud & Clear, [How is streamshare calculated?](https://loudandclear.byspotify.com/faqs/how-is-streamshare-calculated/), and [Spotify Royalties Guide](https://artists.spotify.com/en/royalties-guide)
- Universal Music Group and Deezer, [artist-centric music streaming model](https://www.prnewswire.com/news-releases/universal-music-group-and-deezer-to-launch-the-first-comprehensive-artist-centric-music-streaming-model-301918974.html) (September 2023)
- A. Singh and T. Joachims, [Fairness of Exposure in Rankings](https://arxiv.org/abs/1802.07281), KDD 2018, pp. 2219 to 2228, doi:10.1145/3219819.3220088
