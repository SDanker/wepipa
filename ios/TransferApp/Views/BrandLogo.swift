import SwiftUI

struct BrandLogo: View {
    var url: String? = nil
    let height: CGFloat

    var body: some View {
        Group {
            if let url, let imageURL = URL(string: url) {
                AsyncImage(url: imageURL) { phase in
                    if let image = phase.image {
                        image.resizable().scaledToFit()
                    } else {
                        defaultLogo
                    }
                }
            } else {
                defaultLogo
            }
        }
        .frame(height: height)
        .accessibilityHidden(true)
    }

    private var defaultLogo: some View {
        Image("TransferLogo")
            .resizable()
            .scaledToFit()
            .frame(width: height, height: height)
    }
}
