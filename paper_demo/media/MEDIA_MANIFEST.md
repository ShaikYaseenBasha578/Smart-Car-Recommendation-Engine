# Demo paper media: manifest (step 5, 30 Nov 2026)

| Item | Value |
|---|---|
| Site | https://carrec.onrender.com (live), captured 30 Nov 2026 |
| Code | tag `demo-v1` = `main` 59a5cdf; the app code is the same as 9b1b8c0 (PR #64 changed only `eval/` and `tests/`) |
| Data | `data_as_of`: exported 2026-11-22, phase `kbpipe-ev_range_windsor_brochure_2026-11-22-review` |
| Explanations | `RAG_EXPLAIN=on`, `RAG_EXPLAIN_TIMEOUT=4`, gemini-3.5-flash-lite (set in Render by the owner) |
| Licensing | car photos and review text were hidden at capture time by `licensing.css`; the live site is unchanged. Numeric review scores (e.g. "Reviewers 8/10", "Owners 4.7/5") stay visible; no review sentences are shown |
| Checks | `capture.py --check-only` and the capture run: 6/6 scenes PASS (`checks.json`, `shots/checks.json`); the recording run also reported 6/6 PASS (`timeline.json`) |

## Scenes (queries)
1. Hinglish: "sunroof wali SUV 12 lakh ke andar"
2. Relaxation: "7 seater diesel automatic under 8 lakh". Relaxed: any fuel type; chip "Not met: Petrol, not diesel"
3. Not verified: "sunroof hatchback under 5 lakh". Chip "Not verified: sunroof"
4. Didn't use: "sunroof wali SUV 12 lakh ke andar convertible"
5. Cited explanation: scene 1's top card (Mahindra XUV 3XO), with numbered sources
6. Car page: Mahindra XUV 3XO, variant table, data stamp, CarDekho link

## Video
- **File:** `~/carrec_saved/demo_paper/video/carrec_demo.mp4`, 2:59.4, 1920×1080, H.264, captions burnt in. It is not committed (14.7 MB). The owner uploaded it on 2 Dec 2026 as an unlisted YouTube video: **https://youtu.be/5TtCZUljiKE** (title "CarRec Demo"; the link resolves).
- **Timeline:** in `timeline.json`. Captions are in `captions.srt`.
- **The run used `record.py --base-url https://carrec.onrender.com`.**

## SHA-256
```
d361bfc4493de91343137fb535d2a78e264cf9e09a9249032638dc615215bc62  fig2.png
25fe5eb80d58b6569be8ca2c0cb65402df8d935a9f74a886e15fb7a9cfa93dcb  fig2.pdf
ac46220c02f407a584d4f15754344a5b5072f9d79972ce1315bf6488fe0ab75a  captions.srt
ae6f0484f702de581174b49b62b728f03a0c54a694d8f971bd06844a2783a162  timeline.json
e114c6e119b20a06523a90ebea5d0a5e9ae5386668f34e57c932e6a8d8479626  shots/s1_hinglish_strip.png
c23e3320ba290545607514437d9a2b5111bf90910fb441eb660bfe463239cb80  shots/s1_hinglish_strip_top_card.png
0def64c9a3eda5ce5595d04753e924e986b052444822d47c86bdcd11fe7fef13  shots/s1_hinglish_viewport.png
0d7d4f9efa34bb8b55cd2d54c08e8c9656994d5f359024b71c1de91af476d382  shots/s2_relaxation_banner.png
c23ca3f6d7122b8c7b77d5cb3038c4b5c652c3480769127fcab11d71098d9ca2  shots/s2_relaxation_banner_top_card.png
7905256b2ca516bd6fce03cecf6614b90257c0786f4555494fad31a312c673d5  shots/s2_relaxation_chip.png
8fbf1da2edc548647f0ba59fa2700f00d56ddf64a397eb5214122fa8fa799298  shots/s2_relaxation_viewport.png
5d54903bd0cac01ded3e64f267721bb2fa81e745eeeb255223943170c11b4176  shots/s3_not_verified_banner.png
ed4dea016db7970d24dc2cce01afbfc47b6296b1b82ad960106d2ac8767c5416  shots/s3_not_verified_banner_top_card.png
2a22074c622bdbc3f5adeb69bcc93cd42c6fb838287aa6c685e8a4852221d636  shots/s3_not_verified_chip.png
397b1f8935d5781782b06db5e501ad3b7ac564fd314991eea4f72a6bc043f062  shots/s3_not_verified_viewport.png
633564276c18ec35b7264bb7e7c1be8176f4760dac4a6e34fa928bf49ae48b13  shots/s4_didnt_use_strip.png
62994c4ca478f0ddf004795822b3927ecfc138c569dac2dbce2d8491a0f854b0  shots/s4_didnt_use_strip_top_card.png
81f36db48ddf2848ba6c7beb2e9429ba926e9531ce9fe47e49eff8fd1af4fe58  shots/s4_didnt_use_viewport.png
d7be811537eebf3f4636fe9cf5d357df7fdbea2a6a382696ea171137670409c8  shots/s5_cited_explanation_card.png
63f4578a5d8daea10a529ae9133b5af76dd12934707a48aeab52210de85f0056  shots/s5_cited_explanation_viewport.png
bbb86790725e09e2f9e149aec3346118c56f1853bfef72c78cab10cb24c35b6a  shots/s5_cited_explanation_why.png
dbe9e7810c96b7b92faebe9f1b5e6d69869e69de10b4370876f232a8b6f700ec  shots/s6_car_page_footer.png
156d2d78a95f37c5bf97ba6a4f3bf7bc8528352409cddfbf74ff9008185de09a  shots/s6_car_page_head.png
d68c147d53d54db85659d824e7038538e822a09a818301a6b216f51051bfbe5d  shots/s6_car_page_variants.png
7c70173c759d6955da45cda501bde0765c17839502ae24a3b23bb92312fae047  shots/s6_car_page_viewport.png
b092effaa163db91e46c6b9b1890085343fb0e37935a6915cd6dc8e6c0ff6b76  (local) carrec_demo.mp4
```
