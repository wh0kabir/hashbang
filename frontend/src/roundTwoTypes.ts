export type FixStatus = 'flagged' | 'approved' | 'applied' | 'rejected';
export type GalleryBucket = 'unflagged' | 'pending' | 'confirmed' | 'corrected' | 'quarantined';

export interface GalleryItem {
  imageId: string;
  bucket: GalleryBucket;
  issueCount: number;
}

export interface Fix {
  issueId: string;
  status: FixStatus;
  original: { cls: string; x: number; y: number; w: number; h: number } | null;
  suggested: { cls: string; x: number; y: number; w: number; h: number } | null;
}

export interface AuditProfile {
  allowedClasses: string[];
  minBoxPx: number;
  emptyLabelsValid: boolean;
  duplicatePolicy: 'flag' | 'ignore';
  confidence: number;
}
