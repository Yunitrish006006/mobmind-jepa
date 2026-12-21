package nano;

// One queue per dedicated server, shared across dimensions. No Entity references:
// a ticket can be forgotten safely if a chunk unloads or an actor stops ticking.
final class Scheduler {
    enum Profile { AUTO, FULL, ECO }
    enum Tier {
        NEAR(1,15,5), MID(2,9,2), FAR(4,5,1);
        final int factor,rays,depth;
        Tier(int factor,int rays,int depth){
            this.factor=factor;this.rays=rays;this.depth=depth;
        }
        int interval(int base){return Math.min(base*factor,40);}
        int rays(int base,boolean needsGround){return Math.min(base,needsGround?Math.max(9,rays):rays);}
    }
    static final int DEFAULT_BUDGET=48,MAX_BUDGET=512;
    static Tier tier(Profile profile,int count,double nearestSq,boolean priority){
        if(priority || profile==Profile.FULL || nearestSq<=24*24)return Tier.NEAR;
        if(profile==Profile.ECO)return Tier.FAR;
        // Positive infinity denotes no relevant player in this dimension.
        if(nearestSq==Double.POSITIVE_INFINITY)
            return count<=48?Tier.NEAR:count<=128?Tier.MID:Tier.FAR;
        return nearestSq<=56*56?Tier.MID:Tier.FAR;
    }
    static final class Ticket {
        private Ticket next,prev;
        private long permit=-1;
        private boolean queued;
        int waits;
        long deferrals;
    }
    private Ticket head,tail;
    private long tick;
    private int spare;
    int waiting,normal,priority,blocked,maxWait,peakNormal;
    long totalNormal,totalPriority,totalBlocked;
    void begin(int budget){
        tick++;
        normal=priority=blocked=0;
        spare=budget;
        // Reserve places for older work before entities tick in vanilla order.
        // A missed reservation expires after this tick. No head-of-line blocking.
        while(spare>0 && head!=null){
            Ticket t=head;
            unlink(t);
            t.permit=tick;
            spare--;
        }
    }
    private void unlink(Ticket t){
        if(!t.queued)return;
        if(t.prev==null)head=t.next;else t.prev.next=t.next;
        if(t.next==null)tail=t.prev;else t.next.prev=t.prev;
        t.prev=t.next=null;t.queued=false;waiting--;
    }
    void cancel(Ticket t){
        unlink(t);
        if(t.permit==tick)spare++;
        t.permit=-1;t.waits=0;
    }
    boolean admit(Ticket t,boolean bypass){
        if(bypass){
            cancel(t);
            priority++;totalPriority++;
            return true;
        }
        if(t.permit==tick || (spare>0 && head==null)){
            if(t.permit!=tick)spare--;
            t.permit=-1;t.waits=0;
            normal++;totalNormal++;
            peakNormal=Math.max(peakNormal,normal);
            return true;
        }
        if(!t.queued){
            if(tail==null)head=t;else tail.next=t;
            t.prev=tail;tail=t;t.queued=true;waiting++;
        }
        t.waits++;t.deferrals++;blocked++;totalBlocked++;
        maxWait=Math.max(maxWait,t.waits);
        return false;
    }
}
