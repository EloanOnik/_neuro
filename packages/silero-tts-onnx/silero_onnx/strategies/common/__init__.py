"""Version-independent strategy services."""
from ...common.ssml_lowering import SegmentPlan, SsmlLoweringService, SsmlPlan
from .breaks import (
                                     BreakProcessor,
                                     PauseService,
                                     apply_fx_pauses,
                                     synthesize_with_breaks,
)
from .feeds import FeedBuilder, zero_focus_mask

__all__ = [
                                     "BreakProcessor",
                                     "FeedBuilder",
                                     "PauseService",
                                     "SegmentPlan",
                                     "SsmlLoweringService",
                                     "SsmlPlan",
                                     "apply_fx_pauses",
                                     "synthesize_with_breaks",
                                     "zero_focus_mask",
]
