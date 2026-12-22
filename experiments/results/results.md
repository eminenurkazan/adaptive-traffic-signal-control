# Deney sonuçları: sabit zamanlı (P0) ve adaptif kontrol

`scripts/analyze_results.py` ile üretilmiştir; elle düzenlemeyin.

Koşular: 18 (3 seed × 3 senaryo × 2 mod). Değerler seed ortalaması ± standart sapma. İyileşme = (sabit − adaptif) / sabit; "Kazanılan seed" adaptifin sabitten iyi olduğu seed sayısıdır.

## S1: Normal trafik (baz senaryo)

| Metrik | Sabit | Adaptif | İyileşme | Seed aralığı | Kazanılan seed |
|---|---|---|---|---|---|
| Ort. bekleme süresi (s) | 43,8 ± 7,0 | 38,6 ± 4,0 | **%11,8** | %6,3 … %16,6 | 3/3 |
| Ort. yolculuk süresi (s) | 202,8 ± 8,6 | 196,0 ± 4,4 | **%3,4** | %1,6 … %5,4 | 3/3 |
| Ort. zaman kaybı (s) | 98,5 ± 10,4 | 90,5 ± 6,4 | **%8,1** | %5,3 … %11,4 | 3/3 |
| Ort. durma sayısı (adet) | 2,1 ± 0,3 | 1,9 ± 0,2 | **%9,8** | %4,0 … %17,4 | 3/3 |
| Ort. hız (km/s) | 32,1 ± 1,4 | 33,7 ± 0,9 | **%4,7** | %3,5 … %7,0 | 3/3 |
| Ort. kuyruk (3 kavşak toplamı) (araç) | 21,4 ± 3,6 | 18,7 ± 1,8 | **%12,8** | %5,0 … %18,2 | 3/3 |
| En büyük kuyruk (3 kavşak toplamı) (araç) | 55,0 ± 2,4 | 49,4 ± 1,2 | **%10,3** | %9,2 … %12,3 | 3/3 |
| Araç başına CO2 (g) | 596,7 ± 18,6 | 594,3 ± 11,1 | **%0,4** | −%1,1 … %1,9 | 2/3 |
| Tamamlanan yolculuk (araç) | 798,7 ± 11,0 | 811,7 ± 14,6 | **%1,6** | %1,1 … %2,0 | 3/3 |

## S2: Talep artışı

| Metrik | Sabit | Adaptif | İyileşme | Seed aralığı | Kazanılan seed |
|---|---|---|---|---|---|
| Ort. bekleme süresi (s) | 71,2 ± 12,7 | 54,4 ± 5,1 | **%23,6** | %14,4 … %28,2 | 3/3 |
| Ort. yolculuk süresi (s) | 246,0 ± 16,9 | 227,9 ± 13,3 | **%7,4** | %3,0 … %11,0 | 3/3 |
| Ort. zaman kaybı (s) | 146,1 ± 18,9 | 125,6 ± 12,8 | **%14,1** | %6,8 … %19,9 | 3/3 |
| Ort. durma sayısı (adet) | 3,4 ± 0,7 | 2,8 ± 0,5 | **%19,4** | %6,3 … %33,9 | 3/3 |
| Ort. hız (km/s) | 26,6 ± 2,0 | 29,4 ± 1,8 | **%10,5** | %5,3 … %15,8 | 3/3 |
| Ort. kuyruk (3 kavşak toplamı) (araç) | 38,1 ± 5,2 | 29,2 ± 2,4 | **%23,4** | %16,7 … %26,3 | 3/3 |
| En büyük kuyruk (3 kavşak toplamı) (araç) | 92,4 ± 11,5 | 64,6 ± 1,1 | **%30,1** | %19,7 … %37,1 | 3/3 |
| Araç başına CO2 (g) | 659,3 ± 24,2 | 641,5 ± 17,1 | **%2,7** | %0,5 … %4,0 | 3/3 |
| Tamamlanan yolculuk (araç) | 876,0 ± 23,6 | 906,3 ± 20,8 | **%3,5** | %3,0 … %3,9 | 3/3 |

## S3: Kapasite azalması

| Metrik | Sabit | Adaptif | İyileşme | Seed aralığı | Kazanılan seed |
|---|---|---|---|---|---|
| Ort. bekleme süresi (s) | 57,7 ± 6,0 | 39,7 ± 1,2 | **%31,2** | %24,7 … %34,9 | 3/3 |
| Ort. yolculuk süresi (s) | 228,4 ± 7,5 | 205,7 ± 5,5 | **%9,9** | %7,8 … %11,6 | 3/3 |
| Ort. zaman kaybı (s) | 120,7 ± 7,9 | 94,7 ± 4,2 | **%21,5** | %18,5 … %23,6 | 3/3 |
| Ort. durma sayısı (adet) | 2,4 ± 0,2 | 2,0 ± 0,2 | **%19,4** | %16,5 … %21,2 | 3/3 |
| Ort. hız (km/s) | 28,2 ± 0,7 | 32,1 ± 0,6 | **%13,8** | %12,4 … %14,8 | 3/3 |
| Ort. kuyruk (3 kavşak toplamı) (araç) | 29,0 ± 2,7 | 19,6 ± 0,2 | **%32,6** | %25,3 … %36,1 | 3/3 |
| En büyük kuyruk (3 kavşak toplamı) (araç) | 73,5 ± 5,8 | 51,5 ± 3,3 | **%29,9** | %22,7 … %35,9 | 3/3 |
| Araç başına CO2 (g) | 620,7 ± 18,5 | 602,2 ± 13,9 | **%3,0** | %1,0 … %4,9 | 3/3 |
| Tamamlanan yolculuk (araç) | 784,3 ± 5,5 | 813,3 ± 13,6 | **%3,7** | %2,6 … %4,6 | 3/3 |

## Kavşak başına ortalama kuyruk (ısınma sonrası, araç)

| Senaryo | Kavşak | Sabit | Adaptif | İyileşme |
|---|---|---|---|---|
| S1 | K1 | 5,1 | 5,3 | −%3,1 |
| S1 | K2 | 11,5 | 9,0 | %21,5 |
| S1 | K3 | 4,8 | 4,4 | %8,9 |
| S2 | K1 | 7,0 | 7,4 | −%5,5 |
| S2 | K2 | 23,2 | 16,5 | %28,7 |
| S2 | K3 | 7,9 | 5,2 | %33,6 |
| S3 | K1 | 5,0 | 4,8 | %3,1 |
| S3 | K2 | 18,9 | 10,4 | %45,0 |
| S3 | K3 | 5,1 | 4,3 | %15,5 |

## Koşu başına

| Koşu | Araç | Tamamlanan | Ort. bekleme (s) | Ort. yolculuk (s) | Durma | Hız (km/s) | CO2 (g/araç) | Plan değişikliği | Uçtan uca p95 (ms) |
|---|---|---|---|---|---|---|---|---|---|
| S1_fixed_seed1 | 925 | 806 | 40,6 | 202,1 | 1,97 | 32,6 | 604 | 0 | – |
| S1_fixed_seed2 | 951 | 804 | 39,0 | 194,6 | 1,80 | 33,2 | 575 | 0 | – |
| S1_fixed_seed3 | 913 | 786 | 51,8 | 211,8 | 2,46 | 30,6 | 610 | 0 | – |
| S1_adaptive_seed1 | 925 | 822 | 36,2 | 196,2 | 1,89 | 33,8 | 603 | 3 | 2402 |
| S1_adaptive_seed2 | 951 | 818 | 36,5 | 191,5 | 1,69 | 34,4 | 582 | 8 | 2333 |
| S1_adaptive_seed3 | 913 | 795 | 43,2 | 200,3 | 2,03 | 32,7 | 599 | 10 | 2313 |
| S2_fixed_seed1 | 1031 | 850 | 83,2 | 263,3 | 3,88 | 24,7 | 685 | 0 | – |
| S2_fixed_seed2 | 1051 | 896 | 57,8 | 229,6 | 2,67 | 28,7 | 637 | 0 | – |
| S2_fixed_seed3 | 1042 | 882 | 72,6 | 244,9 | 3,75 | 26,4 | 656 | 0 | – |
| S2_adaptive_seed1 | 1031 | 883 | 59,7 | 242,9 | 3,32 | 27,4 | 661 | 17 | 2289 |
| S2_adaptive_seed2 | 1051 | 923 | 49,5 | 222,8 | 2,51 | 30,3 | 633 | 16 | 2884 |
| S2_adaptive_seed3 | 1042 | 913 | 54,0 | 217,9 | 2,48 | 30,5 | 630 | 14 | 2802 |
| S3_fixed_seed1 | 925 | 787 | 60,0 | 236,1 | 2,69 | 27,6 | 638 | 0 | – |
| S3_fixed_seed2 | 951 | 788 | 50,9 | 221,3 | 2,34 | 28,9 | 601 | 0 | – |
| S3_fixed_seed3 | 913 | 778 | 62,3 | 227,7 | 2,32 | 28,3 | 624 | 0 | – |
| S3_adaptive_seed1 | 925 | 818 | 40,3 | 211,9 | 2,14 | 31,5 | 618 | 3 | 2181 |
| S3_adaptive_seed2 | 951 | 824 | 38,4 | 204,0 | 1,84 | 32,5 | 595 | 5 | 2363 |
| S3_adaptive_seed3 | 913 | 798 | 40,5 | 201,2 | 1,93 | 32,4 | 593 | 7 | 2341 |
