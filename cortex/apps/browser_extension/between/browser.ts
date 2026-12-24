interface Brands { readonly userAgentData?: { readonly brands?: readonly { readonly brand: string }[] }; readonly userAgent?: string }

/** Both browsers run the same files. Only the browser itself knows which one it is. */
export function browser(about: Brands = navigator as Brands): "chrome" | "edge" {
    const named = about.userAgentData?.brands?.some(({ brand }) => brand === "Microsoft Edge") ?? false;
    return named || /\bEdg\//.test(about.userAgent ?? "") ? "edge" : "chrome";
}
