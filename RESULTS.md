# Results

Cost and time per stage, per accepted change and per delivery, from `ledger/` and `deliveries/`. Written by `python -m harness.ops.records`; do not edit by hand above the routing section.

**Cost is reported in tokens.** The ledger's `cost_usd` column is 0 on every row because no prices are configured for the models used (`MODEL_PRICES` is empty), so this file states no dollar figure. Stage seconds are each stage's own running time; stages that run side by side overlap, so their sum is more than the time on the clock.

## Per stage

### contract-check-shop-15de4e2f

| Stage | Runs | Models | Model calls | Tokens in | Tokens out | Seconds | Cost USD |
| --- | --- | --- | --- | --- | --- | --- | --- |
| discover | 1 | gemini-3.5-flash | 3 | 5,189 | 1,114 | 80.2 | 0.00 |
| explore | 1 | gemini-3.5-flash-lite | 3 | 3,561 | 490 | 3.2 | 0.00 |
| analyse | 2 | gemini-3.1-pro-preview, gemini-3.5-flash-lite, gemini-4-hydrogen | 5 | 13,702 | 12,030 | 50.8 | 0.00 |
| implement | 2 | gemini-4-hydrogen | 2 | 11,229 | 11,029 | 40.5 | 0.00 |
| examine | 2 | gemini-3.1-pro-preview | 7 | 21,253 | 25,379 | 69.3 | 0.00 |
| evaluate | 2 | gemini-3.5-flash-lite | 40 | 8,632 | 1,361 | 7.6 | 0.00 |
| mutate | 2 | gemini-3.5-flash-lite | 32 | 6,892 | 1,077 | 20.7 | 0.00 |
| probe | 2 | gemini-3.5-flash-lite | 28 | 6,644 | 924 | 17.6 | 0.00 |
| release | 2 | none | 0 | 0 | 0 | 0.0 | 0.00 |
| deploy | 2 | none | 0 | 0 | 0 | 11.4 | 0.00 |
| **total** | 18 |  | 120 | 77,102 | 53,404 | 301.2 | 0.00 |

### contract-check-shop-57e549e0

| Stage | Runs | Models | Model calls | Tokens in | Tokens out | Seconds | Cost USD |
| --- | --- | --- | --- | --- | --- | --- | --- |
| discover | 1 | gemini-3.5-flash | 3 | 4,508 | 702 | 34.1 | 0.00 |
| explore | 1 | gemini-3.5-flash-lite | 3 | 3,552 | 563 | 5.4 | 0.00 |
| analyse | 2 | gemini-3.5-flash-lite, gemini-4-hydrogen | 3 | 5,737 | 7,784 | 33.1 | 0.00 |
| implement | 2 | gemini-4-hydrogen | 2 | 11,281 | 9,137 | 35.9 | 0.00 |
| examine | 2 | gemini-3.1-pro-preview, gemini-3.8-flash | 5 | 17,137 | 66,380 | 277.3 | 0.00 |
| evaluate | 5 | gemini-3.5-flash-lite | 79 | 19,565 | 2,387 | 19.0 | 0.00 |
| repair | 3 | gemini-3.5-flash | 3 | 20,820 | 21,392 | 94.3 | 0.00 |
| mutate | 2 | gemini-3.5-flash-lite | 29 | 7,618 | 873 | 18.5 | 0.00 |
| release | 2 | none | 0 | 0 | 0 | 0.0 | 0.00 |
| deploy | 2 | none | 0 | 0 | 0 | 12.2 | 0.00 |
| referee | 1 | gemini-3.1-pro-preview | 1 | 1,525 | 564 | 5.6 | 0.00 |
| **total** | 23 |  | 128 | 91,743 | 109,782 | 535.3 | 0.00 |

### contract-check-shop-c89e0f0c

| Stage | Runs | Models | Model calls | Tokens in | Tokens out | Seconds | Cost USD |
| --- | --- | --- | --- | --- | --- | --- | --- |
| discover | 1 | gemini-3.5-flash | 2 | 3,281 | 508 | 76.2 | 0.00 |
| explore | 1 | gemini-3.5-flash-lite | 3 | 3,585 | 134 | 2.4 | 0.00 |
| analyse | 2 | gemini-3.1-pro-preview, gemini-3.5-flash-lite, gemini-4-hydrogen | 5 | 13,172 | 10,711 | 45.1 | 0.00 |
| implement | 2 | gemini-4-hydrogen | 2 | 10,993 | 12,388 | 44.8 | 0.00 |
| examine | 2 | gemini-3.1-pro-preview | 5 | 16,060 | 17,389 | 64.5 | 0.00 |
| evaluate | 2 | gemini-3.5-flash-lite | 26 | 4,488 | 414 | 4.8 | 0.00 |
| mutate | 2 | gemini-3.5-flash-lite | 26 | 4,488 | 415 | 13.6 | 0.00 |
| probe | 2 | gemini-3.5-flash-lite | 24 | 4,664 | 401 | 13.1 | 0.00 |
| release | 2 | none | 0 | 0 | 0 | 0.0 | 0.00 |
| deploy | 2 | none | 0 | 0 | 0 | 12.1 | 0.00 |
| **total** | 18 |  | 93 | 60,731 | 42,360 | 276.6 | 0.00 |

### contract-check-shop-cac159bb

| Stage | Runs | Models | Model calls | Tokens in | Tokens out | Seconds | Cost USD |
| --- | --- | --- | --- | --- | --- | --- | --- |
| discover | 1 | gemini-3.5-flash | 3 | 4,863 | 1,005 | 38.6 | 0.00 |
| explore | 1 | gemini-3.5-flash-lite | 3 | 3,153 | 1,143 | 5.6 | 0.00 |
| analyse | 2 | gemini-3.5-flash-lite, gemini-4-hydrogen | 3 | 5,554 | 8,703 | 30.2 | 0.00 |
| implement | 2 | gemini-4-hydrogen | 2 | 11,938 | 12,140 | 38.7 | 0.00 |
| examine | 2 | gemini-3.1-pro-preview | 4 | 12,300 | 15,547 | 44.1 | 0.00 |
| evaluate | 2 | gemini-3.5-flash-lite | 29 | 6,632 | 1,012 | 6.8 | 0.00 |
| mutate | 2 | gemini-3.5-flash-lite | 25 | 5,682 | 885 | 15.2 | 0.00 |
| release | 2 | none | 0 | 0 | 0 | 0.0 | 0.00 |
| deploy | 2 | none | 0 | 0 | 0 | 5.0 | 0.00 |
| **total** | 16 |  | 69 | 50,122 | 40,435 | 184.2 | 0.00 |

### halden-trail-e387b442

| Stage | Runs | Models | Model calls | Tokens in | Tokens out | Seconds | Cost USD |
| --- | --- | --- | --- | --- | --- | --- | --- |
| discover | 1 | gemini-3.5-flash | 3 | 10,447 | 2,663 | 17.1 | 0.00 |
| explore | 1 | gemini-3.5-flash-lite | 3 | 8,561 | 1,652 | 5.2 | 0.00 |
| analyse | 1 | gemini-4-hydrogen | 1 | 7,919 | 8,489 | 30.1 | 0.00 |
| examine | 1 | gemini-3.1-pro-preview | 5 | 31,697 | 44,353 | 49.3 | 0.00 |
| implement | 1 | gemini-4-hydrogen | 1 | 8,024 | 18,400 | 66.0 | 0.00 |
| evaluate | 7 | gemini-3.5-flash-lite | 257 | 125,561 | 36,191 | 82.1 | 0.00 |
| repair | 6 | gemini-3.5-flash | 6 | 97,361 | 94,091 | 419.1 | 0.00 |
| referee | 2 | gemini-3.1-pro-preview | 28 | 75,876 | 16,040 | 169.9 | 0.00 |
| mutate | 1 | gemini-3.5-flash-lite | 17 | 8,101 | 2,384 | 13.2 | 0.00 |
| release | 1 | none | 0 | 0 | 0 | 0.0 | 0.00 |
| **total** | 22 |  | 321 | 373,547 | 224,263 | 851.9 | 0.00 |

### larkspur-pantry-19aa89d5

| Stage | Runs | Models | Model calls | Tokens in | Tokens out | Seconds | Cost USD |
| --- | --- | --- | --- | --- | --- | --- | --- |
| discover | 1 | claude:sonnet | 2 | 16,136 | 3,720 | 201.2 | 0.00 |
| analyse | 2 | none | 0 | 0 | 0 | 0.0 | 0.00 |
| implement | 2 | none | 0 | 0 | 0 | 0.1 | 0.00 |
| evaluate | 2 | or:anthropic/claude-haiku-5.5 | 99 | 77,828 | 22,667 | 52.8 | 0.02 |
| mutate | 2 | or:anthropic/claude-haiku-5.5 | 100 | 78,478 | 24,163 | 144.9 | 0.02 |
| probe | 2 | or:anthropic/claude-haiku-5.5 | 43 | 32,469 | 11,864 | 68.7 | 0.01 |
| release | 2 | none | 0 | 0 | 0 | 0.0 | 0.00 |
| deploy | 2 | or:anthropic/claude-haiku-5.5 | 1 | 799 | 176 | 11.8 | 0.00 |
| **total** | 15 |  | 245 | 205,710 | 62,590 | 479.6 | 0.05 |

### larkspur-pantry-32ff3bbf

| Stage | Runs | Models | Model calls | Tokens in | Tokens out | Seconds | Cost USD |
| --- | --- | --- | --- | --- | --- | --- | --- |
| discover | 1 | claude:sonnet | 2 | 16,267 | 3,690 | 105.1 | 0.00 |
| analyse | 2 | none | 0 | 0 | 0 | 0.0 | 0.00 |
| implement | 2 | none | 0 | 0 | 0 | 0.1 | 0.00 |
| evaluate | 2 | or:anthropic/claude-haiku-5.5 | 97 | 76,235 | 21,940 | 55.8 | 0.02 |
| mutate | 2 | or:anthropic/claude-haiku-5.5 | 89 | 69,686 | 21,267 | 148.0 | 0.02 |
| probe | 2 | or:anthropic/claude-haiku-5.5 | 40 | 30,076 | 10,659 | 67.9 | 0.01 |
| release | 2 | none | 0 | 0 | 0 | 0.0 | 0.00 |
| deploy | 2 | none | 0 | 0 | 0 | 19.2 | 0.00 |
| **total** | 15 |  | 228 | 192,264 | 57,556 | 396.2 | 0.04 |

### larkspur-pantry-3521213e

| Stage | Runs | Models | Model calls | Tokens in | Tokens out | Seconds | Cost USD |
| --- | --- | --- | --- | --- | --- | --- | --- |
| discover | 1 | claude:sonnet | 2 | 16,160 | 3,681 | 117.5 | 0.00 |
| analyse | 2 | claude:opus, or:anthropic/claude-haiku-5.5 | 13 | 21,817 | 17,924 | 114.0 | 0.00 |
| implement | 2 | claude:opus, or:anthropic/claude-haiku-5.5 | 16 | 54,360 | 25,368 | 149.2 | 0.00 |
| evaluate | 6 | or:anthropic/claude-haiku-5.5 | 325 | 260,311 | 74,387 | 171.0 | 0.06 |
| repair | 3 | claude:sonnet, or:anthropic/claude-haiku-5.5 | 37 | 151,967 | 97,228 | 504.1 | 0.01 |
| mutate | 2 | or:anthropic/claude-haiku-5.5 | 123 | 98,807 | 26,900 | 144.5 | 0.02 |
| probe | 2 | or:anthropic/claude-haiku-5.5 | 47 | 36,372 | 11,321 | 63.4 | 0.01 |
| release | 2 | none | 0 | 0 | 0 | 0.0 | 0.00 |
| deploy | 2 | none | 0 | 0 | 0 | 12.8 | 0.00 |
| examine | 1 | claude:sonnet, or:anthropic/claude-haiku-5.5 | 22 | 74,350 | 40,449 | 207.1 | 0.00 |
| referee | 1 | claude:sonnet, or:anthropic/claude-haiku-5.5 | 7 | 32,936 | 3,857 | 32.9 | 0.00 |
| **total** | 24 |  | 592 | 747,080 | 301,115 | 1516.5 | 0.11 |

### larkspur-pantry-63b8ce1f

| Stage | Runs | Models | Model calls | Tokens in | Tokens out | Seconds | Cost USD |
| --- | --- | --- | --- | --- | --- | --- | --- |
| discover | 1 | claude:sonnet | 2 | 16,516 | 4,828 | 130.1 | 0.00 |
| analyse | 2 | none | 0 | 0 | 0 | 0.0 | 0.00 |
| implement | 2 | none | 0 | 0 | 0 | 0.1 | 0.00 |
| evaluate | 2 | or:anthropic/claude-haiku-5.5 | 99 | 77,828 | 23,091 | 57.3 | 0.02 |
| mutate | 2 | or:anthropic/claude-haiku-5.5 | 100 | 78,478 | 24,229 | 147.9 | 0.02 |
| probe | 2 | or:anthropic/claude-haiku-5.5 | 43 | 32,469 | 11,880 | 69.1 | 0.01 |
| release | 2 | none | 0 | 0 | 0 | 0.0 | 0.00 |
| deploy | 2 | none | 0 | 0 | 0 | 13.5 | 0.00 |
| **total** | 15 |  | 244 | 205,291 | 64,028 | 418.0 | 0.05 |

### larkspur-pantry-aba345c4

| Stage | Runs | Models | Model calls | Tokens in | Tokens out | Seconds | Cost USD |
| --- | --- | --- | --- | --- | --- | --- | --- |
| discover | 2 | gemini-3.5-flash | 5 | 25,569 | 3,600 | 128.9 | 0.00 |
| explore | 2 | gemini-3.5-flash-lite, gemini-4-hydrogen | 4 | 11,715 | 3,958 | 23.1 | 0.00 |
| analyse | 2 | gemini-3.1-pro-preview, gemini-3.5-flash-lite, gemini-4-hydrogen | 6 | 33,936 | 21,250 | 80.3 | 0.00 |
| examine | 3 | gemini-3.1-pro-preview, gemini-3.5-flash-lite | 21 | 87,737 | 75,791 | 176.5 | 0.00 |
| implement | 3 | gemini-3.5-flash-lite, gemini-4-hydrogen | 7 | 32,629 | 45,754 | 159.5 | 0.00 |
| evaluate | 12 | gemini-3.5-flash-lite | 276 | 75,677 | 15,188 | 62.4 | 0.00 |
| repair | 7 | gemini-3.5-flash, gemini-3.5-flash-lite, gemini-4-hydrogen | 14 | 110,287 | 116,634 | 496.0 | 0.00 |
| referee | 2 | gemini-3.1-pro-preview | 16 | 41,132 | 21,077 | 136.5 | 0.00 |
| mutate | 2 | gemini-3.5-flash-lite | 26 | 8,010 | 1,555 | 18.0 | 0.00 |
| probe | 2 | gemini-3.5-flash-lite | 26 | 8,467 | 1,558 | 16.6 | 0.00 |
| release | 2 | none | 0 | 0 | 0 | 0.0 | 0.00 |
| deploy | 2 | gemini-3.5-flash-lite | 1 | 314 | 52 | 13.0 | 0.00 |
| **total** | 41 |  | 402 | 435,473 | 306,417 | 1311.1 | 0.00 |

### larkspur-pantry-c6dc915e

| Stage | Runs | Models | Model calls | Tokens in | Tokens out | Seconds | Cost USD |
| --- | --- | --- | --- | --- | --- | --- | --- |
| discover | 2 | gemini-3.5-flash | 3 | 13,389 | 3,438 | 222.2 | 0.00 |
| explore | 2 | gemini-3.5-flash-lite, gemini-4-hydrogen | 5 | 23,166 | 5,284 | 41.6 | 0.00 |
| analyse | 2 | gemini-3.1-pro-preview, gemini-3.5-flash-lite, gemini-4-hydrogen | 9 | 38,684 | 20,396 | 98.8 | 0.00 |
| examine | 2 | gemini-3.1-pro-preview, gemini-3.5-flash-lite | 9 | 63,371 | 40,266 | 87.0 | 0.00 |
| implement | 2 | gemini-3.5-flash-lite, gemini-4-hydrogen | 3 | 27,853 | 30,844 | 127.0 | 0.00 |
| evaluate | 10 | gemini-3.5-flash-lite | 274 | 85,329 | 21,726 | 66.7 | 0.00 |
| repair | 5 | gemini-3.5-flash, gemini-3.5-flash-lite, gemini-4-hydrogen | 13 | 90,398 | 88,880 | 342.3 | 0.00 |
| referee | 3 | gemini-3.1-pro-preview, gemini-3.5-flash-lite | 24 | 47,869 | 34,002 | 205.6 | 0.00 |
| mutate | 2 | gemini-3.5-flash-lite | 44 | 13,299 | 3,346 | 26.9 | 0.00 |
| probe | 2 | gemini-3.5-flash-lite | 33 | 10,750 | 2,607 | 18.9 | 0.00 |
| release | 2 | none | 0 | 0 | 0 | 0.0 | 0.00 |
| deploy | 2 | none | 0 | 0 | 0 | 11.8 | 0.00 |
| **total** | 36 |  | 417 | 414,108 | 250,789 | 1248.8 | 0.00 |

### larkspur-pantry-f7ff73c5

| Stage | Runs | Models | Model calls | Tokens in | Tokens out | Seconds | Cost USD |
| --- | --- | --- | --- | --- | --- | --- | --- |
| discover | 1 | or:openai/gpt-5.6-luna | 2 | 9,254 | 2,982 | 481.5 | 0.01 |
| explore | 2 | or:anthropic/claude-haiku-5.5, or:anthropic/claude-sonnet-5.5 | 5 | 31,742 | 6,433 | 47.0 | 0.03 |
| analyse | 2 | or:anthropic/claude-sonnet-5.5, or:openai/gpt-5.6-terra | 3 | 88,848 | 41,577 | 309.3 | 0.61 |
| examine | 1 | gemini-3.1-pro-preview, or:openai/gpt-5.6-terra | 11 | 237,976 | 67,546 | 168.4 | 0.15 |
| implement | 1 | gemini-4-hydrogen, or:anthropic/claude-sonnet-5.5 | 2 | 65,704 | 72,200 | 427.1 | 0.47 |
| evaluate | 6 | gemini-3.5-flash-lite | 233 | 119,444 | 20,085 | 58.2 | 0.00 |
| repair | 4 | gemini-3.5-flash, gemini-4-hydrogen | 4 | 119,353 | 110,331 | 384.0 | 0.00 |
| referee | 2 | gemini-3.1-pro-preview | 23 | 116,784 | 46,461 | 278.1 | 0.00 |
| mutate | 1 | gemini-3.5-flash-lite | 37 | 18,877 | 3,021 | 22.9 | 0.00 |
| probe | 1 | gemini-3.5-flash-lite | 26 | 13,158 | 2,093 | 15.8 | 0.00 |
| release | 1 | none | 0 | 0 | 0 | 0.0 | 0.00 |
| deploy | 1 | none | 0 | 0 | 0 | 6.4 | 0.00 |
| **total** | 23 |  | 346 | 821,140 | 372,729 | 2198.6 | 1.26 |

All products: 266 stage runs, 3205 model calls, 3,674,311 tokens in, 1,885,468 tokens out.

## Per order and per accepted change

One line per order that reached a release. A change is an order after a product's first. "Clock" runs from the start of the order's first stage to its release row.

| Product | Kind | Order | Version | Repairs | Model calls | Tokens in | Tokens out | Clock s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| contract-check-shop-15de4e2f | first build | check-order-1 | 1.0.0 | 0 | 65 | 53,351 | 40,707 | 207 |
| contract-check-shop-15de4e2f | change | check-change-1 | 1.1.0 | 0 | 55 | 23,751 | 12,697 | 62 |
| contract-check-shop-57e549e0 | first build | check-order-1 | 1.0.0 | 1 | 54 | 45,911 | 82,671 | 381 |
| contract-check-shop-57e549e0 | change | check-change-1 | 1.1.0 | 2 | 74 | 45,832 | 27,111 | 133 |
| contract-check-shop-c89e0f0c | first build | check-order-1 | 1.0.0 | 0 | 49 | 41,411 | 32,478 | 185 |
| contract-check-shop-c89e0f0c | change | check-change-1 | 1.1.0 | 0 | 44 | 19,320 | 9,882 | 51 |
| contract-check-shop-cac159bb | first build | check-order-1 | 1.0.0 | 0 | 35 | 30,117 | 28,550 | 101 |
| contract-check-shop-cac159bb | change | check-change-1 | 1.1.0 | 0 | 34 | 20,005 | 11,885 | 41 |
| halden-trail-e387b442 | first build | trial-order-1 | 1.0.0 | 6 | 321 | 373,547 | 224,263 | 803 |
| larkspur-pantry-19aa89d5 | first build | larkspur-order-1 | 1.0.0 | 0 | 101 | 88,061 | 28,664 | 332 |
| larkspur-pantry-19aa89d5 | change | larkspur-change-1 | 1.1.0 | 0 | 143 | 116,850 | 33,750 | 150 |
| larkspur-pantry-32ff3bbf | first build | larkspur-order-1 | 1.0.0 | 0 | 101 | 88,192 | 27,902 | 247 |
| larkspur-pantry-32ff3bbf | change | larkspur-change-1 | 1.1.0 | 0 | 127 | 104,072 | 29,654 | 151 |
| larkspur-pantry-3521213e | first build | larkspur-order-1 | 1.0.0 | 1 | 142 | 159,652 | 61,925 | 406 |
| larkspur-pantry-3521213e | change | larkspur-change-1 | 1.1.0 | 2 | 450 | 587,428 | 239,190 | 978 |
| larkspur-pantry-63b8ce1f | first build | larkspur-order-1 | 1.0.0 | 0 | 101 | 88,441 | 29,832 | 264 |
| larkspur-pantry-63b8ce1f | change | larkspur-change-1 | 1.1.0 | 0 | 143 | 116,850 | 34,196 | 156 |
| larkspur-pantry-aba345c4 | first build | larkspur-order-1 | 1.0.0 | 6 | 295 | 348,056 | 256,585 | 2350 |
| larkspur-pantry-aba345c4 | change | larkspur-change-1 | 1.1.0 | 1 | 106 | 87,103 | 49,780 | 175 |
| larkspur-pantry-c6dc915e | first build | larkspur-order-1 | 1.0.0 | 4 | 271 | 309,228 | 181,721 | 1211 |
| larkspur-pantry-c6dc915e | change | larkspur-change-1 | 1.1.0 | 1 | 146 | 104,880 | 69,068 | 296 |
| larkspur-pantry-f7ff73c5 | first build | larkspur-order-1 | 1.0.0 | 4 | 346 | 821,140 | 372,729 | 2049 |

## Per delivery

From `deliveries/<product>.jsonl`. Seconds is the time the harness took to answer. Files written before 17 December have no model columns; those deliveries show "not recorded".

| Product | Deliveries | Status | Served by version | Median s | Slowest s | Model use per delivery |
| --- | --- | --- | --- | --- | --- | --- |
| contract-check-shop-0a6c7f38 | 3 | deferred 2, handled 1 | 1.0.0: 3 | 2.16 | 4.51 | not recorded |
| contract-check-shop-15de4e2f | 3 | handled 3 | 1.0.0: 3 | 1.88 | 2.65 | 0.67 calls, 173 tokens |
| contract-check-shop-1ec5a68e | 3 | deferred 2, handled 1 | 1.0.0: 3 | 0.62 | 1.05 | not recorded |
| contract-check-shop-57e549e0 | 3 | handled 3 | 1.0.0: 3 | 2.54 | 3.31 | 0.33 calls, 80 tokens |
| contract-check-shop-91b9267b | 3 | deferred 2, handled 1 | 1.0.0: 3 | 7.44 | 15.19 | not recorded |
| contract-check-shop-c89e0f0c | 3 | handled 3 | 1.0.0: 3 | 1.98 | 2.46 | 0.67 calls, 127 tokens |
| contract-check-shop-cac159bb | 3 | handled 3 | 1.0.0: 3 | 1.76 | 2.58 | 0.67 calls, 176 tokens |
| contract-check-shop-d67916 | 3 | deferred 2, handled 1 | 1.0.0: 3 | 1.06 | 5.49 | not recorded |
| contract-check-shop-f4b6e0a4 | 3 | deferred 2, handled 1 | 1.0.0: 3 | 0.80 | 2.17 | not recorded |
| halden-trail-1607f05a | 47 | deferred 21, handled 26 | 1.0.0: 24, 1.1.0: 23 | 32.38 | 50.02 | not recorded |
| halden-trail-5f55fd60 | 47 | deferred 46, handled 1 | 1.0.0: 24, 1.1.0: 23 | 1.60 | 23.98 | not recorded |
| halden-trail-a7d9a723 | 47 | deferred 5, handled 42 | 1.0.0: 24, 1.1.0: 23 | 6.52 | 42.53 | not recorded |
| halden-trail-e387b442 | 13 | deferred 1, handled 12 | 1.0.0: 13 | 0.83 | 0.98 | 0.77 calls, 475 tokens |
| larkspur-pantry-19aa89d5 | 311 | deferred 85, handled 226 | 1.0.0: 158, 1.1.0: 153 | 6.50 | 50.07 | 0.70 calls, 716 tokens |
| larkspur-pantry-32ff3bbf | 310 | deferred 176, handled 134 | 1.0.0: 156, 1.1.0: 154 | 50.01 | 50.08 | 0.47 calls, 476 tokens |
| larkspur-pantry-3521213e | 311 | deferred 69, handled 242 | 1.0.0: 265, 1.1.0: 46 | 7.49 | 50.08 | 0.77 calls, 766 tokens |
| larkspur-pantry-63b8ce1f | 311 | deferred 8, handled 303 | 1.0.0: 158, 1.1.0: 153 | 4.91 | 50.02 | 0.96 calls, 969 tokens |
| larkspur-pantry-aba345c4 | 311 | deferred 309, handled 2 | 1.0.0: 161, 1.1.0: 150 | 3.46 | 50.02 | 0.95 calls, 334 tokens |
| larkspur-pantry-c6dc915e | 311 | deferred 252, handled 59 | 1.0.0: 168, 1.1.0: 143 | 18.06 | 50.04 | 0.67 calls, 268 tokens |
| larkspur-pantry-f7ff73c5 | 274 | deferred 92, handled 182 | 1.0.0: 274 | 5.73 | 50.04 | 0.07 calls, 42 tokens |

## Routing

Each stage is given to a named agent; each agent has a difficulty; `MODEL_ROUTES` turns a difficulty into a
model, with a second model to fall back on (`src/harness/factory/agents.py`, `src/harness/factory/llm.py`,
`src/harness/config.py`). The ledger writes the agent, difficulty and model of every stage run.

| Agent | Stage | Difficulty | Route (first choice, fallback) |
| --- | --- | --- | --- |
| interviewer | discover | medium | gemini-3.5-flash, gemini-3.8-flash |
| explorer | explore | easy | gemini-3.5-flash-lite, gemini-3.1-flash-lite |
| analyst | analyse | hard | gemini-4-hydrogen, gemini-3.1-pro-preview |
| builder | implement | hard | gemini-4-hydrogen, gemini-3.1-pro-preview |
| examiner | examine | review | gemini-3.1-pro-preview, gemini-3.8-flash |
| fixer | repair | medium, moved to hard when a repair does not help | gemini-3.5-flash, then gemini-4-hydrogen |
| referee | referee | review | gemini-3.1-pro-preview, gemini-3.8-flash |
| reader | evaluate, mutate, live deliveries | easy | gemini-3.5-flash-lite, gemini-3.1-flash-lite |

The table above is the route of the Halden Trail build, the contract checks and Larkspur runs 1 and 2. Larkspur
runs 4 to 7 ran on the routes below (`MODEL_ROUTES` in `.env`; the `model` column of their ledgers shows them).
Run 3 was in between: OpenRouter models first on hard and review, Gemini as fallback (change 8).

| Difficulty | Agents | Route in runs 4 to 7 (first choice, fallback) |
| --- | --- | --- |
| easy | explorer, reader | `or:anthropic/claude-haiku-5.5`, `claude:haiku` |
| medium | interviewer, fixer | `claude:sonnet` |
| hard | analyst, builder | `claude:opus`, `claude:sonnet` |
| review | examiner, referee | `claude:sonnet`, `claude:opus` |

### Routing changes, with reason and effect

Only effects that a kept file shows are given a figure. Where the trial that motivated a change left no file
in this repository, that is said, and no figure is claimed.

1. **One model for everything → a route per difficulty** (commit `9ba74f7`, 17 December).
   Reason: reading a ticket and writing the app are not the same risk; a strong model on every call spends the
   budget on lookups. Effect, from `ledger/halden-trail-e387b442.jsonl`: of 321 model calls in the build, 277
   (evaluate, mutate, explore) ran on the easy route, 9 on medium (discover, repair), 33 on review (examine,
   referee) and 2 on hard (analyse, implement). The 6 repairs on the medium route raised the gate from 11 of 39
   checks to 36 of 39.
2. **The examiner and referee use a different model from the builder** (the `review` route, commit `9ba74f7`).
   Reason: a check written by the model that wrote the code repeats its reading of the rules. Effect: in every
   ledger file the `examine` and `referee` rows name `gemini-3.1-pro-preview` and the `implement` rows name
   `gemini-4-hydrogen`. Whether this catches more faults than one shared model was not measured.
3. **`gemini-4-carbon` removed from the review route** (17 December, same commit).
   Reason: in a trial it did not answer an examiner batch within the 180-second limit. Effect: no file of that
   trial was kept, so no figure is claimed. In the kept ledgers the examine stage on `gemini-3.1-pro-preview`
   took 49 s (`halden-trail-e387b442`) and 28 s (`contract-check-shop-cac159bb`, first build). In
   `contract-check-shop-57e549e0` the first build's examine stage took 261 s and its row names both
   `gemini-3.1-pro-preview` and the fallback `gemini-3.8-flash`: the first choice failed on at least one call
   and the fallback answered. The stage's time still varies widely.
4. **The fixer starts at medium and is moved to hard only when a repair passes no more checks than before**
   (commit `9ba74f7`). Reason: most repairs are small. Effect: in the Halden and contract-check ledgers every
   repair ran on `gemini-3.5-flash` (medium) and the move was not triggered. It was triggered in the first three
   Larkspur builds, and the `repair` rows there name `gemini-4-hydrogen` with difficulty `hard`. The gate
   counts before and after each repair, from the `evaluate` notes of the ledgers:

   | Ledger | Repairs on medium | Repairs on hard |
   | --- | --- | --- |
   | `larkspur-pantry-aba345c4` | 7→10 of 25, 10→11 of 24, 11→11 of 24 | 11→10 of 24, 10→13 of 24 |
   | `larkspur-pantry-c6dc915e` | 18→20 of 29, 20→15 of 26 | 15→22 of 26, 22→24 of 25 |
   | `larkspur-pantry-f7ff73c5` | 29→28 of 51 | 29→29 of 42, 29→36 of 42, 36→36 of 42 |

   Read plainly: the medium fixer's later repairs gained nothing or lost checks (two of six went down), and the
   builds reached their release counts only after the move to hard. The hard fixer is not reliable either: one
   of its seven repairs lost a check and two changed nothing. In run 4 the fixer on `claude:sonnet` (medium)
   took the change order from 50 to 56 of 60 and then down to 52 of 59 with its second repair; the harness kept
   the better build. The counts are not like for like across rows, because the referee withdraws checks
   between rounds.
5. **Antigravity CLI routes (`agy:`) switched off** (17 December). Reason: one build used most of a weekly
   quota. Effect: no ledger of that build was kept; no figure is claimed.
6. **Thinking effort set per difficulty** (`EFFORT` in `llm.py`: low for easy and medium, medium for hard and
   review; commit `9ba74f7`). Reason: on these models thinking tokens count against the answer's length limit,
   and a first trial returned code cut off mid-line. Effect: no file of the failed trial was kept; in the kept
   ledgers no `analyse` or `implement` stage failed.
7. **Routes to the Claude Code CLI (`claude:`) added** (19 December, after run 3). Reason: the Gemini credit was
   spent and the OpenRouter allowance could not pay for a build. Effect, from
   `ledger/larkspur-pantry-3521213e.jsonl` (run 4): the change order was analysed and built on `claude:opus` and
   examined, repaired and refereed on `claude:sonnet`; its first gate pass was 50 of 60 checks and it was
   released at 52 of 59 with 12 of 12 planted bugs caught. The Gemini-built change orders of runs 1 and 2 were
   released at 26 of 28 and 19 of 22. These are different check sets, so the three are not a like-for-like
   comparison. Cost: the CLI reports tokens and no price, so these rows carry `cost_usd` 0 (CLAIMS gap 44).
   The change order of run 4 used 587,428 tokens in and 239,190 out.
8. **OpenRouter added as a second provider, with a spending cap per order** (18 December, after run 2;
   `OPENROUTER_ORDER_USD`). Reason: run 2 scored 65 with a mold of 13 rules; a stronger analyst and builder were
   wanted for the first build. Effect, from `ledger/larkspur-pantry-f7ff73c5.jsonl` (run 3): the analyst on
   `or:anthropic/claude-sonnet-5.5` wrote 27 rules against 13 in run 2 and 11 in run 1, the examiner wrote 51
   checks against 29, and the build was released at 36 of 42. Recorded cost $1.26: analyse $0.61, implement
   $0.47, examine $0.15. Negative effects: the cap of $0.75 did not hold, because calls running side by side
   each passed the test before any was billed (CLAIMS gap 38, fixed since); the build used 821,140 tokens in and
   372,729 out against 309,228 and 181,721 in run 2; and with the money gone the change order of run 3 failed in
   `analyse` (its ledger row is a `ModelError`) and run 3 scored 63.
9. **The reader moved from `gemini-3.5-flash-lite` to `or:anthropic/claude-haiku-5.5`** (19 December, run 4).
   Reason: the Gemini credit was spent, and the reader is the one agent the serving app cannot do without.
   Effect: the same app and the same 42 checks were gated five times. With the Gemini reader in run 3 the last
   round passed 36 of 42 (`ledger/larkspur-pantry-f7ff73c5.jsonl`); with the Haiku reader in runs 4, 5, 6 and 7
   the first round passed 40 of 42 each time. So four checks changed side with the reader alone. This also
   shows a weakness: the gate's count depends on the model that reads the ticket, not only on the app. Cost of
   one gate pass of 42 checks: 40 calls, $0.008. Cost of reading the tickets of a whole shift in run 7: 299
   calls, $0.05 (`deliveries/larkspur-pantry-63b8ce1f.jsonl`).
10. **A repeated order starts from its last release, and a repeated change order from its earlier release**
   (19 December; `last_release`, `last_change` in `factory/pipeline.py`). Reason: the same order arrived in
   every run, and rebuilding it cost the most and decided the least. Effect: `analyse` and `implement` rows
   with 0 model calls in the ledgers of runs 4 to 7. First build: 821,140 tokens in (run 3) against 88,441
   (run 7). Change order: 587,428 tokens in (run 4) against 116,850 (run 7), and live about two and a half
   minutes after it arrived where run 4 took 15. What it did not gain: the mold is run 3's, so the answers of
   later runs were recorded and not used; the same two failing checks were released four times; and the scores
   of runs 4 to 7 (87, 87, 85, 95) follow Sim Hours' outages and one harness fault, not this rule.
11. **Review models compared, as far as the kept ledgers allow.** No build was run twice on the same mold with
   two review models, so this is a table of what each did, not a controlled comparison.

   | Ledger, order | Examiner and referee | Checks written | First gate pass | Failing checks the referee withdrew as wrong | Planted bugs caught |
   | --- | --- | --- | --- | --- | --- |
   | `larkspur-pantry-aba345c4`, first build | `gemini-3.1-pro-preview` | 25 for 11 rules | 7 of 25 | 1 of 15, then 1 of 1 | 5 of 12 |
   | `larkspur-pantry-c6dc915e`, first build | `gemini-3.1-pro-preview` | 29 for 13 rules | 18 of 29 | 3 of 9, then 1 of 3 | 12 of 12 |
   | `larkspur-pantry-f7ff73c5`, first build | `gemini-3.1-pro-preview` | 51 for 27 rules | 29 of 51 | 9 of 22, then 0 of 1 | 12 of 12 |
   | `larkspur-pantry-3521213e`, change order | `claude:sonnet` | 29 for 6 rules | 50 of 60 | 1 of 4 | 12 of 12 |

   What it shows: with the Gemini review model the referee judged 15 of 51 failing checks to be wrong checks;
   with `claude:sonnet` 1 of 4. That is too few cases, on different orders, to say which reviews better. One
   thing is worse in the `claude:sonnet` row: examiner and referee were the same model, and the fixer was too,
   so the referee judged checks its own model had written. The builder was a different model (`claude:opus`)
   in every row.
