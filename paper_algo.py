"""Paper-only strategy helpers; no broker order interface."""
import math

def plan(price, stop, direction, capital, risk):
    d = 1 if direction == 'Bullish' else -1
    gap = d*(price-stop)
    if not all(math.isfinite(x) for x in (price,stop,capital,risk)) or min(price,stop,capital,risk,gap)<=0: return None
    qty=min(int(capital/price),int(risk/gap))
    target=price+d*2*gap
    if qty<1 or target<=0: return None
    return dict(entry=price,stop=stop,target=target,quantity=qty,direction=direction)

def clear_path(entry,target,direction,zones):
    opposite='SUPPLY' if direction=='Bullish' else 'DEMAND'
    for z in zones:
        if z['bias']!=opposite: continue
        lo,hi=sorted((float(z['proximal']),float(z['distal'])))
        if lo<=max(entry,target) and hi>=min(entry,target): return False
    return True
