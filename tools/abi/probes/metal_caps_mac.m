/*
 * metal_caps_mac.m: Mac native Metal device capability & alignment baseline probe.
 * Also cross-compiles cleanly for arm64e iOS to run on K90 against AnnibaleMetal.
 */
#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
#include <stdio.h>

#include "abi_record.h"

int
main(void)
{
	@autoreleasepool {
		id<MTLDevice> dev = MTLCreateSystemDefaultDevice();
		if (dev == nil) {
			fprintf(stderr, "metal_caps: MTLCreateSystemDefaultDevice returned nil\n");
			return 2;
		}
		MTLSize tg = [dev maxThreadsPerThreadgroup];
		abi_record("device.unified_memory", "%d", [dev hasUnifiedMemory] ? 1 : 0);
		abi_record("device.max_threads_per_tg", "%lux%lux%lu",
		    (unsigned long)tg.width, (unsigned long)tg.height, (unsigned long)tg.depth);
		abi_record("device.max_tg_memory_bytes", "%lu", (unsigned long)[dev maxThreadgroupMemoryLength]);
#if TARGET_OS_OSX
#pragma clang diagnostic push
#pragma clang diagnostic ignored "-Wdeprecated-declarations"
		abi_record("device.depth24_stencil8", "%d", [dev isDepth24Stencil8PixelFormatSupported] ? 1 : 0);
#pragma clang diagnostic pop
#else
		abi_record("device.depth24_stencil8", "0");
#endif
		abi_record("device.sample_count_1", "%d", [dev supportsTextureSampleCount:1] ? 1 : 0);
		abi_record("device.sample_count_2", "%d", [dev supportsTextureSampleCount:2] ? 1 : 0);
		abi_record("device.sample_count_4", "%d", [dev supportsTextureSampleCount:4] ? 1 : 0);
		abi_record("device.sample_count_8", "%d", [dev supportsTextureSampleCount:8] ? 1 : 0);

		const struct { const char *name; MTLPixelFormat fmt; } fmts[] = {
			{ "r8_unorm",      MTLPixelFormatR8Unorm },
			{ "rg8_unorm",     MTLPixelFormatRG8Unorm },
			{ "rgba8_unorm",   MTLPixelFormatRGBA8Unorm },
			{ "bgra8_unorm",   MTLPixelFormatBGRA8Unorm },
			{ "bgra8_srgb",    MTLPixelFormatBGRA8Unorm_sRGB },
			{ "rgb10a2_unorm", MTLPixelFormatRGB10A2Unorm },
			{ "bgr10a2_unorm", MTLPixelFormatBGR10A2Unorm },
			{ "rg32_float",    MTLPixelFormatRG32Float },
			{ "rgba16_float",  MTLPixelFormatRGBA16Float },
			{ "rgba32_float",  MTLPixelFormatRGBA32Float },
		};
		for (size_t i = 0; i < sizeof(fmts) / sizeof(fmts[0]); i++) {
			char k[64];
			NSUInteger lin = [dev minimumLinearTextureAlignmentForPixelFormat:fmts[i].fmt];
			snprintf(k, sizeof(k), "linear_align.%s", fmts[i].name);
			abi_record(k, "%lu", (unsigned long)lin);
		}
		abi_record("texbuf_align.equals_linear_rgba8", "%d",
		    [dev minimumTextureBufferAlignmentForPixelFormat:MTLPixelFormatRGBA8Unorm] ==
		    [dev minimumLinearTextureAlignmentForPixelFormat:MTLPixelFormatRGBA8Unorm] ? 1 : 0);
		abi_record("texbuf_align.equals_linear_rgba16f", "%d",
		    [dev minimumTextureBufferAlignmentForPixelFormat:MTLPixelFormatRGBA16Float] ==
		    [dev minimumLinearTextureAlignmentForPixelFormat:MTLPixelFormatRGBA16Float] ? 1 : 0);
		abi_record("texbuf_align.equals_linear_rgba32f", "%d",
		    [dev minimumTextureBufferAlignmentForPixelFormat:MTLPixelFormatRGBA32Float] ==
		    [dev minimumLinearTextureAlignmentForPixelFormat:MTLPixelFormatRGBA32Float] ? 1 : 0);

		abi_end();
	}
	return 0;
}
