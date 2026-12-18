/* Decode the compressed texture levels the driver's ANNIBALE_THUMB_RAW dump reassembled
 * (tools/k90auto/thumbs.py writes rawdump-PTR.json + rawdump-PTR-LK.bin), using the Mac's
 * own GPU: every level is uploaded into a Metal texture of the very format the dump names,
 * drawn point-sampled into an RGBA8 target, and written out as a PNG.
 *
 * usage: astc-decode rawdump-PTR.json [outdir]
 *
 * Building it is once per host:  clang -o astc-decode astc-decode.m -framework Foundation \
 *   -framework Metal -framework ImageIO -framework CoreGraphics -fobjc-arc
 */
#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
#import <ImageIO/ImageIO.h>
#import <CoreGraphics/CoreGraphics.h>

/* The ASTC entries of MTLPixelFormat, by the headers: 186+k sRGB, 204+k LDR, in the order
 * 4x4 5x4 5x5 6x5 6x6 skip 8x5 8x6 8x8 10x5 10x6 10x8 10x10 12x10 12x12 (k = 0..14, 5 unused). */
static const struct { const char *name; unsigned long ldr, srgb; } kFormats[] = {
    { "ASTC_4x4",   204, 186 }, { "ASTC_5x4",   205, 187 }, { "ASTC_5x5",   206, 188 },
    { "ASTC_6x5",   207, 189 }, { "ASTC_6x6",   208, 190 }, { "ASTC_8x5",   210, 192 },
    { "ASTC_8x6",   211, 193 }, { "ASTC_8x8",   212, 194 }, { "ASTC_10x5",  213, 195 },
    { "ASTC_10x6",  214, 196 }, { "ASTC_10x8",  215, 197 }, { "ASTC_10x10", 216, 198 },
    { "ASTC_12x10", 217, 199 }, { "ASTC_12x12", 218, 200 },
};

/* BC formats the same dump can carry, in case a texture is not ASTC. */
static const struct { const char *name; unsigned long format; } kBC[] = {
    { "BC1_RGBA", 130 }, { "BC1_RGBA_sRGB", 131 }, { "BC2_RGBA", 132 }, { "BC2_RGBA_sRGB", 133 },
    { "BC3_RGBA", 134 }, { "BC3_RGBA_sRGB", 135 }, { "BC4_RUnorm", 140 }, { "BC4_RSnorm", 141 },
    { "BC5_RGUnorm", 142 }, { "BC5_RSnorm", 143 }, { "BC6H_RGBFloat", 150 }, { "BC6H_RGBUfloat", 151 },
    { "BC7_RGBAUnorm", 152 }, { "BC7_RGBAUnorm_sRGB", 153 },
};

static NSString *shaderSource = @"\
#include <metal_stdlib>\n\
using namespace metal;\n\
struct Out { float4 pos [[position]]; float2 uv; };\n\
vertex Out vs(uint vid [[vertex_id]]) {\n\
    float2 p = float2((vid << 1) & 2, vid & 2) * 2.0 - 1.0;\n\
    Out o; o.pos = float4(p, 0, 1); o.uv = float2((p.x + 1) * 0.5, (1 - p.y) * 0.5); return o;\n\
}\n\
fragment float4 fs(Out in [[stage_in]], texture2d<float> tex [[texture(0)]]) {\n\
    constexpr sampler s(filter::nearest, address::clamp_to_edge, coord::normalized);\n\
    return tex.sample(s, in.uv, level(0));\n\
}\n";

static int writePNG(NSString *path, const uint8_t *rgba, unsigned width, unsigned height) {
    CGColorSpaceRef space = CGColorSpaceCreateDeviceRGB();
    CGContextRef ctx = CGBitmapContextCreate(NULL, width, height, 8, width * 4, space,
                                             kCGImageAlphaPremultipliedLast);
    if (!ctx) { fprintf(stderr, "no bitmap context\n"); return 1; }
    uint8_t *dst = CGBitmapContextGetData(ctx);
    memcpy(dst, rgba, (size_t)width * height * 4);
    CGImageRef image = CGBitmapContextCreateImage(ctx);
    NSURL *url = [NSURL fileURLWithPath:path];
    CGImageDestinationRef dest = CGImageDestinationCreateWithURL((__bridge CFURLRef)url,
                                                                 CFSTR("public.png"), 1, NULL);
    if (!dest) { fprintf(stderr, "no image destination\n"); return 1; }
    CGImageDestinationAddImage(dest, image, NULL);
    bool ok = CGImageDestinationFinalize(dest);
    CFRelease(dest); CGImageRelease(image); CGContextRelease(ctx); CGColorSpaceRelease(space);
    return ok ? 0 : 1;
}

int main(int argc, char **argv) {
    @autoreleasepool {
        if (argc < 2) {
            fprintf(stderr, "usage: astc-decode rawdump-PTR.json [outdir]\n");
            return 2;
        }
        NSString *manifestPath = [NSString stringWithUTF8String:argv[1]];
        NSString *outdir = argc > 2 ? [NSString stringWithUTF8String:argv[2]]
                                    : [manifestPath stringByDeletingLastPathComponent];
        NSData *manifestData = [NSData dataWithContentsOfFile:manifestPath];
        if (!manifestData) { fprintf(stderr, "cannot read %s\n", argv[1]); return 1; }
        NSDictionary *manifest = [NSJSONSerialization JSONObjectWithData:manifestData options:0 error:nil];
        NSString *mtlName = manifest[@"mtl"];
        unsigned long pixelFormat = 0;
        for (unsigned i = 0; i < sizeof(kFormats) / sizeof(kFormats[0]); i++) {
            NSString *ldr = [NSString stringWithFormat:@"MTLPixelFormat%s_LDR", kFormats[i].name];
            NSString *srgb = [NSString stringWithFormat:@"MTLPixelFormat%s_sRGB", kFormats[i].name];
            if ([mtlName isEqualToString:ldr]) pixelFormat = kFormats[i].ldr;
            if ([mtlName isEqualToString:srgb]) pixelFormat = kFormats[i].srgb;
        }
        for (unsigned i = 0; i < sizeof(kBC) / sizeof(kBC[0]) && !pixelFormat; i++) {
            NSString *name = [NSString stringWithFormat:@"MTLPixelFormat%s", kBC[i].name];
            if ([mtlName isEqualToString:name]) pixelFormat = kBC[i].format;
        }
        if (!pixelFormat) {
            fprintf(stderr, "format %s is not one this decoder knows\n", [mtlName UTF8String]);
            return 1;
        }
        id<MTLDevice> device = MTLCreateSystemDefaultDevice();
        if (!device) { fprintf(stderr, "no Metal device on this host\n"); return 1; }
        NSError *error = nil;
        id<MTLLibrary> library = [device newLibraryWithSource:shaderSource options:nil error:&error];
        if (!library) {
            fprintf(stderr, "shader compile: %s\n", [[error description] UTF8String]);
            return 1;
        }
        MTLRenderPipelineDescriptor *pd = [[MTLRenderPipelineDescriptor alloc] init];
        pd.vertexFunction = [library newFunctionWithName:@"vs"];
        pd.fragmentFunction = [library newFunctionWithName:@"fs"];
        pd.colorAttachments[0].pixelFormat = MTLPixelFormatRGBA8Unorm;
        id<MTLRenderPipelineState> pipeline = [device newRenderPipelineStateWithDescriptor:pd error:&error];
        if (!pipeline) {
            fprintf(stderr, "pipeline: %s\n", [[error description] UTF8String]);
            return 1;
        }
        id<MTLCommandQueue> queue = [device newCommandQueue];
        NSString *dir = [manifestPath stringByDeletingLastPathComponent];
        int rc = 0;
        for (NSDictionary *level in manifest[@"levels_desc"]) {
            NSString *file = level[@"file"];
            unsigned width = [level[@"width"] unsignedIntValue];
            unsigned height = [level[@"height"] unsignedIntValue];
            unsigned stride = [level[@"stride"] unsignedIntValue];
            unsigned levelNo = [level[@"level"] unsignedIntValue];
            NSData *bytes = [NSData dataWithContentsOfFile:[dir stringByAppendingPathComponent:file]];
            if (!bytes) {
                fprintf(stderr, "level %u: cannot read %s\n", levelNo, [file UTF8String]);
                rc = 1; continue;
            }
            MTLTextureDescriptor *td = [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:pixelFormat
                                                                                        width:width height:height mipmapped:NO];
            td.usage = MTLTextureUsageShaderRead;
            td.storageMode = MTLStorageModeManaged;
            id<MTLTexture> texture = [device newTextureWithDescriptor:td];
            if (!texture) {
                fprintf(stderr, "level %u: texture creation failed (%ux%u fmt %lu)\n",
                        levelNo, width, height, pixelFormat);
                rc = 1; continue;
            }
            [texture replaceRegion:MTLRegionMake2D(0, 0, width, height) mipmapLevel:0
                         withBytes:[bytes bytes] bytesPerRow:stride];
            MTLTextureDescriptor *rd = [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:MTLPixelFormatRGBA8Unorm
                                                                                        width:width height:height mipmapped:NO];
            rd.usage = MTLTextureUsageRenderTarget | MTLTextureUsageShaderRead;
            rd.storageMode = MTLStorageModeManaged;
            id<MTLTexture> target = [device newTextureWithDescriptor:rd];
            id<MTLCommandBuffer> commands = [queue commandBuffer];
            MTLRenderPassDescriptor *pass = [MTLRenderPassDescriptor renderPassDescriptor];
            pass.colorAttachments[0].texture = target;
            pass.colorAttachments[0].loadAction = MTLLoadActionClear;
            pass.colorAttachments[0].storeAction = MTLStoreActionStore;
            id<MTLRenderCommandEncoder> enc = [commands renderCommandEncoderWithDescriptor:pass];
            [enc setRenderPipelineState:pipeline];
            [enc setFragmentTexture:texture atIndex:0];
            [enc drawPrimitives:MTLPrimitiveTypeTriangle vertexStart:0 vertexCount:3];
            [enc endEncoding];
            [commands addCompletedHandler:^(id<MTLCommandBuffer> cb) {}];
            [commands commit];
            [commands waitUntilCompleted];
            size_t rowBytes = width * 4;
            NSMutableData *rgba = [NSMutableData dataWithLength:rowBytes * height];
            [target getBytes:[rgba mutableBytes] bytesPerRow:rowBytes
                  fromRegion:MTLRegionMake2D(0, 0, width, height) mipmapLevel:0];
            NSString *base = [[manifestPath lastPathComponent] stringByDeletingPathExtension];
            NSString *out = [outdir stringByAppendingPathComponent:
                [NSString stringWithFormat:@"%@-L%u-decoded.png", base, levelNo]];
            if (writePNG(out, [rgba bytes], width, height)) {
                fprintf(stderr, "level %u: png write failed\n", levelNo);
                rc = 1;
            } else {
                printf("%s\n", [out UTF8String]);
            }
        }
        return rc;
    }
}
