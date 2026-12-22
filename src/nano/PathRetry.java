package nano;

import nano.Goals.Goal;

// Throttle fresh path searches only. Native navigation, turning and collision
// handling continue every tick. No world references or per-attempt allocation.
final class PathRetry {
    private int next,extraUntil,delay;
    private long origin;
    private Goal previous;

    void reset(){
        previous=null;
        next=extraUntil=delay=0;
    }

    static boolean routine(Goal goal){
        return goal==Goal.EXPLORE || goal==Goal.SEARCH || goal==Goal.RETURN || goal==Goal.GROUP;
    }
    boolean ready(int now,long block,Goal goal){
        return now>=next && (previous!=goal || origin!=block || now>=extraUntil);
    }
    boolean allow(int now,long block,Goal goal,boolean urgent){
        if(now<next)return false;
        boolean routine=!urgent && routine(goal);
        if(routine && previous==goal && origin==block && now<=extraUntil+20){
            if(now<extraUntil)return false;
            delay=Math.min(80,delay*2);
        }else delay=20;
        previous=routine?goal:null;
        origin=block;
        next=now+20;
        extraUntil=now+delay;
        return true;
    }
}
