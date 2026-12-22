package nano;

import static nano.Goals.Goal.*;

public final class PathRetryTest {
    public static void main(String[] args){
        PathRetry retry=new PathRetry();
        for(var goal:nano.Goals.Goal.values())
            assert PathRetry.routine(goal)==(goal==RETURN || goal==SEARCH || goal==EXPLORE || goal==GROUP);
        // Planning a sidestep never commits the fallback search budget.
        for(int i=0;i<60;i++)assert retry.ready(0,17,RETURN);
        assert retry.allow(0,17,RETURN,false);
        assert !retry.ready(19,18,GROUP);
        assert retry.ready(20,17,RETURN) && retry.allow(20,17,RETURN,false);
        assert !retry.ready(40,17,RETURN) && retry.ready(40,18,RETURN) && retry.ready(40,17,GROUP);
        assert retry.ready(60,17,RETURN) && retry.allow(60,17,RETURN,false);
        retry.reset();
        int attempts=0;
        for(int t=0;t<200;t++)if(retry.allow(t,17,SEARCH,false)){
            assert t==0 || t==20 || t==60 || t==140;
            attempts++;
        }
        assert attempts==4;
        // Extra delay must not carry over into an emergency, a changed
        // origin block, another goal, a later incident or a dimension.
        assert retry.allow(200,17,FLEE,true);
        assert !retry.allow(219,17,FLEE,true);
        assert retry.allow(220,17,FLEE,true);
        assert retry.allow(240,17,SEARCH,false);
        assert retry.allow(260,17,SEARCH,false);
        assert retry.allow(280,18,SEARCH,false);
        assert retry.allow(300,18,SEARCH,false);
        assert retry.allow(320,18,FORAGE,false);
        assert retry.allow(340,18,EXPLORE,false);
        assert retry.allow(360,18,EXPLORE,false);
        assert retry.allow(380,18,EXPLORE,true);
        assert retry.allow(400,18,EXPLORE,false);
        assert retry.allow(420,18,EXPLORE,false);
        assert retry.allow(600,18,EXPLORE,false);
        assert retry.allow(620,18,EXPLORE,false);
        retry.reset();
        assert retry.allow(621,18,EXPLORE,false);
        System.out.println("Path retry bounds, progress, urgency and reset OK");
    }
}
