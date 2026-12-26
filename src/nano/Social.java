package nano;

import java.util.ArrayList;
import java.util.List;
import java.util.Objects;
import java.util.UUID;

// One living cow's immutable attachment. Strength is evaluated against world
// time even while unloaded. Only a new encounter writes another snapshot.
record Social(List<Tie> ties) {
    static final int LIMIT=8, GAP=20, DECAY=200, FAMILIAR=3, MAX=6;
    static final Social EMPTY=new Social(List.of());
    Social {
        if(ties.size()>LIMIT)throw new IllegalArgumentException("Too many companions");
        ties=List.copyOf(ties);
        if(!distinct(ties))throw new IllegalArgumentException("Duplicate companion");
    }
    static boolean distinct(List<Tie> ties){
        for(int i=1;i<ties.size();i++)for(int j=0;j<i;j++)
            if(ties.get(i).id.equals(ties.get(j).id))return false;
        return true;
    }
    record Tie(UUID id,long tick,int score) {
        Tie {
            Objects.requireNonNull(id);
            if(tick<0 || score<1 || score>MAX)throw new IllegalArgumentException("Invalid encounter");
        }
        int strength(long now){
            if(now<tick)return 0;
            return (int)Math.max(0,score-(now-tick)/DECAY);
        }
    }
    int strength(UUID id,long now){
        for(var tie:ties)if(tie.id.equals(id))return tie.strength(now);
        return 0;
    }
    Social encounter(UUID self,UUID other,long now){
        if(now<0 || self.equals(other))return this;
        int score=1;
        Tie weakest=null;
        for(var tie:ties){
            int value=tie.strength(now);
            if(value>0 && tie.id.equals(other)){
                if(now-tie.tick<GAP)return this;
                score=Math.min(MAX,value+1);
                break;
            }
            if(weakest==null || value<weakest.strength(now))weakest=tie;
        }
        boolean full=ties.size()==LIMIT && strength(other,now)==0;
        if(full && weakest.strength(now)>score)return this;
        var next=new ArrayList<Tie>(LIMIT);
        for(var tie:ties){
            if(tie.strength(now)<=0 || tie.id.equals(other) || full && tie==weakest)continue;
            next.add(tie);
        }
        next.add(new Tie(other,now,score));
        return new Social(next);
    }

    // A jump during escape preserves the accepted bearing. New observations
    // still require stable footing, including on the immediate FLEE rescan.
    enum Access {
        BLOCKED, RETAIN_ONLY, FULL;
        boolean retain(Warning received,long now){
            return this!=BLOCKED && received!=null && !received.expired(now);
        }
    }
    static Access access(boolean blocked,boolean grounded){
        if(blocked)return Access.BLOCKED;
        return grounded?Access.FULL:Access.RETAIN_ONLY;
    }

    // Only direct perception can publish this transient escape bearing.
    // Latency consumes the receiver's escape time. No target or position.
    record Warning(long tick,float yaw) {
        static final int FRESH=15, LIFETIME=20;
        Warning {
            if(tick<0 || !Float.isFinite(yaw))throw new IllegalArgumentException("Invalid warning");
        }
        boolean audible(long now,int strength,double distanceSq,long lastAccepted){
            return tick>lastAccepted && strength>=FAMILIAR && distanceSq>=0 && distanceSq<=36 && now>=tick && now-tick<FRESH;
        }
        boolean expired(long now){return now<tick || now-tick>=LIFETIME;}
    }
}
