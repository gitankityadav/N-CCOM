import './BrandLogo.css'

// The company logo, shown as supplied: never recoloured, cropped or redrawn. Size it with CSS width only, so the
// image keeps its own aspect ratio. To change the logo, replace public/brand/tcs-logo.jpg and the size below.
export const LOGO = { src: '/brand/tcs-logo.jpg', alt: 'Tata Consultancy Services', width: 1280, height: 373 }

export default function BrandLogo({ className = '' }) {
  return <img className={`brand-logo ${className}`} src={LOGO.src} alt={LOGO.alt} width={LOGO.width} height={LOGO.height} decoding="async" />
}
