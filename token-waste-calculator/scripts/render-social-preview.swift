import AppKit

let width = 1200
let height = 630
let bitmap = NSBitmapImageRep(
    bitmapDataPlanes: nil, pixelsWide: width, pixelsHigh: height, bitsPerSample: 8,
    samplesPerPixel: 4, hasAlpha: true, isPlanar: false, colorSpaceName: .deviceRGB,
    bytesPerRow: 0, bitsPerPixel: 0
)!
NSGraphicsContext.saveGraphicsState()
NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: bitmap)

func color(_ red: Double, _ green: Double, _ blue: Double) -> NSColor {
    NSColor(srgbRed: red, green: green, blue: blue, alpha: 1)
}
func rectangle(_ x: Double, _ y: Double, _ w: Double, _ h: Double, _ radius: Double, _ paint: NSColor) {
    paint.setFill()
    NSBezierPath(roundedRect: NSRect(x: x, y: Double(height) - y - h, width: w, height: h),
                 xRadius: radius, yRadius: radius).fill()
}
func text(_ value: String, _ x: Double, _ top: Double, _ size: Double, _ weight: NSFont.Weight, _ paint: NSColor) {
    let attributes: [NSAttributedString.Key: Any] = [.font: NSFont.systemFont(ofSize: size, weight: weight), .foregroundColor: paint]
    let string = NSAttributedString(string: value, attributes: attributes)
    string.draw(at: NSPoint(x: x, y: Double(height) - top - string.size().height))
}

let background = color(0.07, 0.23, 0.20)
let panel = color(0.10, 0.29, 0.25)
let light = color(0.96, 0.99, 0.98)
let mint = color(0.73, 0.95, 0.81)
let muted = color(0.79, 0.90, 0.86)
rectangle(0, 0, 1200, 630, 0, background)
rectangle(76, 64, 54, 54, 12, color(0.10, 0.37, 0.30))
for (index, height) in [12.0, 18, 24, 30].enumerated() {
    rectangle(86 + Double(index) * 9, 106 - height, 4, height, 2, mint)
}
text("TokenCost", 146, 67, 34, .bold, light)
text("FinOps for AI & LLM Workloads", 76, 157, 25, .semibold, mint)
text("Optimize AI Usage.", 76, 218, 59, .bold, light)
text("Reduce LLM Costs.", 76, 292, 59, .bold, light)
text("Compare recorded usage and optimization", 76, 396, 26, .regular, muted)
text("strategies to forecast potential savings.", 76, 432, 26, .regular, muted)
text("Vaithiyanathan Sriram", 76, 531, 23, .semibold, light)
rectangle(791, 157, 333, 350, 24, panel)
text("ILLUSTRATIVE DEMO", 824, 192, 18, .semibold, muted)
text("35.4%", 824, 237, 57, .bold, mint)
text("fewer total tokens", 824, 306, 23, .medium, light)
text("Baseline", 824, 363, 18, .medium, muted)
rectangle(824, 394, 267, 12, 6, color(0.53, 0.72, 0.66))
text("Optimized", 824, 430, 18, .medium, muted)
rectangle(824, 460, 172, 12, 6, mint)

NSGraphicsContext.restoreGraphicsState()
try bitmap.representation(using: .png, properties: [:])!.write(to: URL(fileURLWithPath: CommandLine.arguments[1]))
