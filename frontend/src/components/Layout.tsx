import BrandMark from './BrandMark'

interface Props {
  children: React.ReactNode
  maxWidth?: 'sm' | 'md' | 'lg' | 'xl'
  showBrand?: boolean
  brandTitle?: string
  brandSubtitle?: string
}

export default function Layout({
  children,
  maxWidth = 'md',
  showBrand = true,
  brandTitle = 'Psymedics',
  brandSubtitle = 'Personalized comfort practice',
}: Props) {
  const widths = {
    sm: 'max-w-sm',
    md: 'max-w-md',
    lg: 'max-w-lg',
    xl: 'max-w-xl',
  }

  return (
    <div className="app-shell flex flex-col items-center justify-center px-4 py-8 sm:py-10">
      <div className={`w-full ${widths[maxWidth]} animate-fade-up`}>
        {showBrand && (
          <div className="mb-6 text-center sm:mb-8">
            <BrandMark size="md" className="mb-3 animate-float sm:mb-4" />
            <h1 className="font-display text-3xl font-semibold tracking-tight text-ink">
              {brandTitle}
            </h1>
            <p className="mt-1.5 text-sm text-ink-soft">{brandSubtitle}</p>
          </div>
        )}
        {children}
      </div>
    </div>
  )
}
