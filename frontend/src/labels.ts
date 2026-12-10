// Plain-English names and one-line explanations for every issue type (shared by all pages).
import type { IssueType } from './types'

export const ISSUE_INFO: Record<IssueType, { label: string; what: string; source: 'AI' | 'Rules' }> = {
  missing_annotation: { label: 'Missing label', source: 'AI', what: 'The detector sees an object that has no box drawn around it.' },
  wrong_class: { label: 'Wrong class', source: 'AI', what: 'A box is in the right place but names the wrong object.' },
  bad_box_position: { label: 'Badly placed box', source: 'AI', what: 'The box only partly covers the object the detector found.' },
  duplicate_image: { label: 'Exact duplicate', source: 'Rules', what: 'The same file appears twice in the dataset.' },
  near_duplicate_image: { label: 'Near-duplicate', source: 'Rules', what: 'Two photos look almost identical (perceptual hash).' },
  corrupt_image: { label: 'Broken image', source: 'Rules', what: 'The image file cannot be opened.' },
  invalid_annotation: { label: 'Invalid box', source: 'Rules', what: 'A box leaves the image, has no size, is tiny, or the label line is malformed.' },
  empty_label: { label: 'No labels', source: 'Rules', what: 'The photo has no boxes at all.' },
}

export const issueLabel = (t: string) => ISSUE_INFO[t as IssueType]?.label ?? t.replace(/_/g, ' ')

export const SAMPLE_PHOTO_NOTE =
  'Demo note: the coco128 sample photos are shown only to illustrate how the review works. They are public sample data, not our own.'
