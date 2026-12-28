package nano;

import java.util.Comparator;
import java.util.HashMap;
import java.util.List;
import java.util.TreeSet;

// One server level, only positions with outstanding consumption. The same
// game clock drives queries and expiry, including time spent in unloaded chunks.
final class FoodStock {
    static final int CAPACITY=Needs.MAX, LIMIT=65536;
    private static final int DELAY=40, RATE=CAPACITY/2400, REOPEN=CAPACITY/4;

    record Patch(long pos,long tick,int left) {
        Patch {
            if(tick<0 || left<0 || left>=CAPACITY)throw new IllegalArgumentException("Invalid patch");
        }
        int remaining(long now){
            if(now<=tick)return left;
            long growing=now-tick-DELAY;
            if(growing<=0)return left;
            if(growing>=2400)return CAPACITY;
            return Math.min(CAPACITY,left+(int)growing*RATE);
        }
        long fullAt(){
            int ticks=DELAY+(CAPACITY-left+RATE-1)/RATE;
            return Math.min(tick,Long.MAX_VALUE-ticks)+ticks;
        }
        boolean available(long now){
            // Only actual exhaustion closes a patch. A small last bite is
            // still edible and failed attempts never postpone regrowth.
            return left>0 || remaining(now)>=REOPEN;
        }
    }

    private final HashMap<Long,Patch> used=new HashMap<>();
    private final TreeSet<Patch> expiry=new TreeSet<>(Comparator.comparingLong(Patch::fullAt)
        .thenComparingLong(Patch::pos));

    FoodStock(){}
    FoodStock(List<Patch> saved){
        if(saved.size()>LIMIT)throw new IllegalArgumentException("Too many food patches");
        for(var patch:saved){
            if(used.put(patch.pos,patch)!=null)throw new IllegalArgumentException("Duplicate food patch");
            expiry.add(patch);
        }
    }
    List<Patch> snapshot(){return List.copyOf(expiry);}
    boolean empty(){return used.isEmpty();}
    boolean expire(long now){
        int before=used.size();
        while(!expiry.isEmpty() && expiry.first().remaining(now)==CAPACITY)
            used.remove(expiry.pollFirst().pos);
        return before!=used.size();
    }
    int remaining(long pos,long now){
        var patch=used.get(pos);
        return patch==null?CAPACITY:patch.remaining(now);
    }
    boolean available(long pos,long now){
        var patch=used.get(pos);
        // At the safety limit defer new sites instead of evicting live debt.
        return patch==null?used.size()<LIMIT:patch.available(now);
    }
    // Called on the server thread. Check and debit together even if several
    // animals saw the same food before any of them reached it.
    int consume(long pos,long now,int requested){
        if(requested<=0 || now<0)return 0;
        expire(now);
        if(!available(pos,now))return 0;
        int amount=remaining(pos,now);
        int taken=Math.min(requested,amount);
        var next=new Patch(pos,now,amount-taken);
        var old=used.put(pos,next);
        if(old!=null)expiry.remove(old);
        expiry.add(next);
        return taken;
    }
}
