package nano;

// A single reusable, allocation-free auction per brain. Scores are rule utilities,
// not model probabilities. Only legal goals enter the competition.
final class Goals {
    enum Goal { IDLE, FLEE, PURSUE, GROUP, RETURN, EXPLORE, SEARCH, FORAGE, EAT, REST,
        TEMPT, FOLLOW_PARENT, BREED, SIT, FOLLOW_OWNER, BEG, DEFEND, AVOID,
        COMBAT, SWIM, ROOST, TRADE, VILLAGE, SLEEP, BREAK_DOOR, TRAMPLE_EGG, TRAVEL, COURT, REJOIN, TEND }
    Goal best=Goal.IDLE,runner=Goal.IDLE;
    private Goal previous=Goal.IDLE;
    int score,second;
    void offer(Goal goal,int value){
        if(goal==previous)value+=7;
        if(value>score){
            runner=best;second=score;
            best=goal;score=value;
        }else if(value>second){
            runner=goal;second=value;
        }
    }
    boolean wantsFood(Needs n){
        return n.hunger()>=(best==Goal.EAT || best==Goal.FORAGE?1800:5400);
    }
    Goal choose(Needs n,boolean danger,boolean safeToStop,boolean prey,boolean group,
                double homeDistSq,boolean foodVisible,boolean inReach,float social,float curiosity){
        return choose(n,danger,safeToStop,prey,group,homeDistSq,foodVisible,inReach,social,curiosity,Goal.IDLE);
    }
    Goal choose(Needs n,boolean danger,boolean safeToStop,boolean prey,boolean group,
                double homeDistSq,boolean foodVisible,boolean inReach,float social,float curiosity,Goal route){
        boolean feed=wantsFood(n);
        previous=best;
        best=runner=Goal.IDLE;
        score=second=0;
        offer(Goal.EXPLORE,12+(int)(8*curiosity));
        if(group)offer(Goal.GROUP,31+(int)(15*social));
        // A dispatched walker is allowed to travel beyond its usual range.
        // A return journey keeps its destination after entering that range.
        if(route==Goal.TRAVEL){
            if(!feed && n.fatigue()<7200)offer(Goal.TRAVEL,68);
        }else if(route==Goal.RETURN || homeDistSq>100)offer(Goal.RETURN,28+(int)Math.min(32,homeDistSq/18));
        if(prey)offer(Goal.PURSUE,56+n.hunger()/240);
        if(feed){
            if(inReach && safeToStop)offer(Goal.EAT,60+n.hunger()/160);
            else if(foodVisible)offer(Goal.FORAGE,35+n.hunger()/160);
            else offer(Goal.SEARCH,10+n.hunger()/200);
        }
        if(safeToStop && n.fatigue()>=(previous==Goal.REST?2400:7200))
            offer(Goal.REST,40+n.fatigue()/150);
        if(danger)offer(Goal.FLEE,200);
        return best;
    }
}
