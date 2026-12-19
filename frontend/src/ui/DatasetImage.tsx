// Loads a dataset photo: first from the API (imageUrl), then, if that fails (Vercel, where the
// server has no dataset files, or server down), from the bundled copy in
// /demo-images/<report id>/<relative path>, then from the bundled coco128 copy in
// /coco128/<relative path>. If all fail it shows an "Image unavailable" frame and never draws
// the overlay, so boxes never float over nothing.
import { useState, type ReactNode } from 'react'
import { ImageOff } from 'lucide-react'
import { imageUrl } from '../api'
import { cx } from './kit'

const encodePath = (path: string) => path.split('/').map(encodeURIComponent).join('/')
export const demoImageUrl = (reportId: string, path: string) =>
  `/demo-images/${encodeURIComponent(reportId)}/${encodePath(path)}`
const bundledCocoUrl = (path: string) => `/coco128/${encodePath(path)}`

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

  const sources = [primarySrc || imageUrl(reportId, path), demoImageUrl(reportId, path), bundledCocoUrl(path)]
  if (cur.stage >= sources.length) {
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

  const src = sources[cur.stage]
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
