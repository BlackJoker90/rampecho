/*
 * Copyright (c) 2021-2022 Juan Francisco Loya
 *
 * This program is free software: you can redistribute it and/or modify
 * it under the terms of the GNU General Public License as published by
 * the Free Software Foundation; either version 3 of the License, or
 * (at your option) any later version.

 * This program is distributed in the hope that it will be useful,
 * but WITHOUT ANY WARRANTY; without even the implied warranty of
 * MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
 * GNU General Public License for more details.

 * You should have received a copy of the GNU General Public License
 * along with this program.  If not, see <http://www.gnu.org/licenses/>.
 *
 * See the File README and COPYING for more detail about License
 *
*/


#pragma once

class RGB
{
public:
	int R;
	int G;
	int B;

	RGB(int r, int g, int b)
	{
		R = r;// * 0.8588235 + 16.0;
		G = g;// * 0.8588235 + 16.0;
		B = b;// * 0.8588235 + 16.0;
//		R = r * 0.856305 + 16.0 << (bits - 8);
//		G = g * 0.856305 + 16.0 << (bits - 8);
//		B = b * 0.856305 + 16.0 << (bits - 8);
	}

	bool Equals(RGB rgb)
	{
		return (R == rgb.R) && (G == rgb.G) && (B == rgb.B);
	}
};

class YCbCr
{
public:
	float Y;
	float Cb;
	float Cr;


	YCbCr(float y, float cb, float cr)
	{
		Y = y;
		Cb = cb;
		Cr = cr;
	}

	bool Equals(YCbCr ycbcr)
	{
		return (Y == ycbcr.Y) && (Cb == ycbcr.Cb) && (Cr == ycbcr.Cr);
	}
};

/*
 * Luma/chroma coefficients for an AVI colorimetry value (DRM "Colorimetry"
 * connector enum as passed through map_kms_colorspace). d = 2*(1-Kb),
 * e = 2*(1-Kr).
 *   9 BT2020_RGB / 10 BT2020_YCC              -> BT.2020
 *   1 SMPTE_170M_YCC, 3 XVYCC_601, 5 SYCC_601,
 *   6 OPYCC_601                                -> BT.601
 *   everything else (0 Default, 2 BT709_YCC)   -> BT.709 (HD/UHD default;
 *                       an SD mode maps 0 to 1 first, YCbCrMatrixColorimetry)
 * 8 BT2020_CYCC (constant luminance) is no 3x3 matrix and cannot be encoded
 * here; it falls to BT.709 like the rest.
 */
struct YCbCrCoeffs
{
	float Kr;
	float Kg;
	float Kb;
	float d;
	float e;
};

/* The same, exactly: the standards give them with four decimals, here per
   10000. */
struct YCbCrRatios
{
	int kr;
	int kg;
	int kb;
	int d;
	int e;
};

/*
 * The colorimetry whose matrix a Y'CbCr picture must be encoded with, given
 * the one sent in the AVI InfoFrame and the active line count. The kernel
 * (linux 5.10 hdmi_colorimetry_val[]) sends No Data (C=0) for 0 Default and
 * for values past BT2020_YCC (11/12 DCI-P3; a hand-edited negative value
 * reaches the kernel as 0 through drm_override); the Sink then takes the default
 * colorimetry of CTA-861-F 5.1: SMPTE 170M (BT.601) for an SD format (fewer
 * than 720 active lines), BT.709 for HD and 2160p. vactive 0 = unknown: HD.
 */
static inline int YCbCrMatrixColorimetry(int colorimetry, int vactive) {
	bool no_data = (colorimetry <= 0 || colorimetry > 10);
	if (no_data && vactive > 0 && vactive < 720)
		return 1;
	return colorimetry;
}

static inline YCbCrRatios YCbCrRatiosForColorimetry(int colorimetry) {
	if (colorimetry == 9 || colorimetry == 10) {
		YCbCrRatios bt2020 = { 2627, 6780, 593, 18814, 14746 };
		return bt2020;
	}
	if (colorimetry == 1 || colorimetry == 3 || colorimetry == 5 || colorimetry == 6) {
		YCbCrRatios bt601 = { 2990, 5870, 1140, 17720, 14020 };
		return bt601;
	}
	YCbCrRatios bt709 = { 2126, 7152, 722, 18556, 15748 };
	return bt709;
}

static inline YCbCrCoeffs YCbCrCoeffsForColorimetry(int colorimetry) {
	YCbCrRatios r = YCbCrRatiosForColorimetry(colorimetry);
	YCbCrCoeffs k = { r.kr / 10000.0f, r.kg / 10000.0f, r.kb / 10000.0f, r.d / 10000.0f, r.e / 10000.0f };
	return k;
}

/*
 * Chroma scale for the YCbCr encode. HDMI YCbCr defaults to limited range,
 * so rgb_quant_range 0 (Default) behaves like 1 (Limited); only 2 is Full.
 */
static inline void YCbCrRangeScalars(int bits, int rgb_quant_range, int &scalar1, int &scalar2) {
	if (rgb_quant_range == 2) {
		scalar1 = 256 << (bits - 8);
		scalar2 = 255 << (bits - 8);
	} else {
		scalar1 = 224 << (bits - 8);
		scalar2 = 219 << (bits - 8);
	}
}

/* n / d (d > 0) rounded to the nearest integer, an exact half up. */
static inline long long YCbCrRound(long long n, long long d) {
	long long v = 2 * n + d;
	long long q = v / (2 * d);
	return (v % (2 * d) < 0) ? q - 1 : q;
}

static inline int YCbCrClampCode(long long v, int max_code) {
	return v < 0 ? 0 : (v > max_code ? max_code : (int)v);
}

/*
 * A colour in the draw depth (BITS) as its Y'CbCr codes, in integers: Y =
 * Kr R + Kg G + Kb B, Cb = (B - Y) / d and Cr = (R - Y) / e times
 * scalar1 / scalar2, plus the offset. The codes that lie close to a half
 * came out one off in float32 (as PGenerator 1.6 computes them): BT.2020
 * 10-bit 64,156,319 has Cb 608.499983 and was drawn with 609. An exact
 * half (Y of some BT.601 and BT.709 colours) goes up, as before. Codes the
 * depth does not have are clamped first, for the background as for a patch
 * (ofSet10bitColor).
 */
static YCbCr RGB2YCbCr(RGB rgb, int bits, int colorimetry, int rgb_quant_range) {
	YCbCrRatios k = YCbCrRatiosForColorimetry(colorimetry);
	/* Full range 0-255: 256/255, Limited range: 224/219 */
	int scalar1;
	int scalar2;
	YCbCrRangeScalars(bits, rgb_quant_range, scalar1, scalar2);
	int offset = 128 << (bits - 8);
	int max_code = (1 << bits) - 1;
	long long R = YCbCrClampCode(rgb.R, max_code), G = YCbCrClampCode(rgb.G, max_code), B = YCbCrClampCode(rgb.B, max_code);

	long long Y = YCbCrRound(k.kr * R + k.kg * G + k.kb * B, 10000);
	/* 1 - Kb is d / 2, 1 - Kr is e / 2 */
	long long Cb = offset + YCbCrRound((-k.kr * R - k.kg * G + (k.d / 2) * B) * scalar1, (long long)k.d * scalar2);
	long long Cr = offset + YCbCrRound(((k.e / 2) * R - k.kg * G - k.kb * B) * scalar1, (long long)k.e * scalar2);

	// Clamp to the framebuffer's code range [0, 2^bits - 1] so out-of-range
	// chroma (e.g. full-range RGB on a limited YCbCr link) matches the GPU
	// fragment shader instead of wrapping modulo 256 in 8-bit ofBackground().
	return YCbCr(YCbCrClampCode(Y, max_code), YCbCrClampCode(Cb, max_code), YCbCrClampCode(Cr, max_code));
}

static RGB YCbCrToRGB(YCbCr ycbcr, int bits, int colorimetry, int rgb_quant_range) {
	YCbCrCoeffs k = YCbCrCoeffsForColorimetry(colorimetry);
	/* Full range 0-255: 256/255, Studio range: 256/219, Limited range: 224/219 */
	int scalar1;
	int scalar2;
	YCbCrRangeScalars(bits, rgb_quant_range, scalar1, scalar2);
	int offset = 128 << (bits - 8);
	float d = k.d, e = k.e;
	float r = ycbcr.Y + (ycbcr.Cr - offset) * scalar2/scalar1 * e;
	float g = ycbcr.Y + (ycbcr.Cb - offset) * scalar2/scalar1 * -k.Kb*d/k.Kg + (ycbcr.Cr - offset) * scalar2/scalar1 * -k.Kr*e/k.Kg;
	float b = ycbcr.Y + (ycbcr.Cb - offset) * scalar2/scalar1 * d;

	return RGB((int)r, (int)g, (int)b);
}