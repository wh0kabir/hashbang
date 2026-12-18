// Loads a dataset photo: first from the API (imageUrl), then, if that fails (static deploy,
// server down), from /demo-images/<original relative path>. If both fail it shows an
// "Image unavailable" frame and never draws the overlay, so boxes never float over nothing.
import { useState, type ReactNode } from 'react'
import { ImageOff } from 'lucide-react'
import { imageUrl } from '../api'
import { cx } from './kit'

export const demoImageUrl = (path: string) => `/demo-images/${path.split('/').map(encodeURIComponent).join('/')}`

interface Props {
  reportId: string
  path: string
  primarySrc?: string // e.g. a gallery thumb_url; defaults to imageUrl(reportId, path)
  alt?: string
  imgClassName?: string
  frameClassName?: string // size of the "unavailable" frame
  overlay?: ReactNode // drawn on top only after the image has loaded
  lazy?: boolean
  wrapClassName?: string
}

export default function DatasetImage({
  reportId,
  path,
  primarySrc,
  alt,
  imgClassName,
  frameClassName,
  overlay,
  lazy,
  wrapClassName,
}: Props) {
  const id = `${reportId}|${path}|${primarySrc ?? ''}`
  const [state, setState] = useState({ id, stage: 0, loaded: false })
  // A new photo starts again from the API source.
  const cur = state.id === id ? state : { id, stage: 0, loaded: false }

  if (cur.stage >= 2) {
    return (
      <div
        className={cx(
          'flex flex-col items-center justify-center gap-2 rounded-[20px] bg-card-alt text-sm text-ink-muted',
          frameClassName ?? 'aspect-[4/3] w-full',
        )}
        role="img"
        aria-label={`Image unavailable: ${path}`}
      >
        <ImageOff size={22} />
        Image unavailable
      </div>
    )
  }

  const src = cur.stage === 0 ? primarySrc || imageUrl(reportId, path) : demoImageUrl(path)
  return (
    <div className={wrapClassName ?? 'relative inline-block max-w-full align-top'}>
      <img
        key={src}
        src={src}
        alt={alt ?? path}
        loading={lazy ? 'lazy' : undefined}
        className={cx('block', imgClassName)}
        onLoad={() => setState({ id, stage: cur.stage, loaded: true })}
        onError={() => setState({ id, stage: cur.stage + 1, loaded: false })}
      />
      {cur.loaded && overlay}
    </div>
  )
}
