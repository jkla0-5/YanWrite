"""Combine the two separately fitted estimates with the rubric-based task evidence."""
import math
def combine(r,a,b):
    # Both estimates share a reader check. Keep its ceiling when the purpose is reversed.
    if r['x'][5]:
        return min(r['cap'],math.floor((a+b)/2+.5))
    value=.55*a+.25*b+.20*r['base']
    # A confirmed purpose and several actionable details protect an otherwise readable letter
    # from multiple penalties for the same surface mistakes. This is a floor relative to the
    # rule estimate and cannot yield a top-band mark on its own.
    if r['base']>=7 and r['x'][9]>=.70 and r['x'][11]==1 and r['x'][12]==0 and r['x'][4]==0:
        value=max(value,r['base']-1)
    return int(max(0,min(r['cap'],math.floor(value+.5))))
