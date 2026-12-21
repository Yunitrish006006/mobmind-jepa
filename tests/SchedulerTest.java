package nano;

import static nano.Scheduler.*;
import static nano.Scheduler.Profile.*;
import static nano.Scheduler.Tier.*;

public final class SchedulerTest {
    public static void main(String[] args){
        double none=Double.POSITIVE_INFINITY;
        assert tier(AUTO,48,none,false)==NEAR;
        assert tier(AUTO,49,none,false)==MID;
        assert tier(AUTO,128,none,false)==MID;
        assert tier(AUTO,129,none,false)==FAR;
        assert tier(AUTO,2,56*56,false)==MID;
        assert tier(AUTO,2,56*56+1,false)==FAR;
        assert tier(AUTO,1000,24*24,false)==NEAR;
        assert tier(AUTO,1000,24*24+1,false)==MID;
        assert tier(FULL,1000,none,false)==NEAR;
        assert tier(ECO,1,none,false)==FAR && tier(ECO,1,none,true)==NEAR;
        assert tier(ECO,1,24*24,false)==NEAR;
        assert FAR.rays(15,true)==9 && FAR.rays(15,false)==5 && NEAR.rays(5,true)==5;
        assert FAR.interval(20)==40 && FAR.interval(5)==20 && MID.interval(10)==20;
        // A fixed entity iteration order must not starve the end of the list.
        Scheduler s=new Scheduler();
        Ticket[] herd=new Ticket[601];
        int[] runs=new int[herd.length];
        for(int i=0;i<herd.length;i++)herd[i]=new Ticket();
        for(int tick=0;tick<601;tick++){
            s.begin(7);
            for(int i=0;i<herd.length;i++)if(s.admit(herd[i],false))runs[i]++;
            assert s.normal==7 && s.waiting==594;
        }
        System.out.println(java.util.Arrays.stream(runs).summaryStatistics());
        for(int n:runs)assert n>=6 && n<=8:n;
        for(Ticket t:herd)s.cancel(t);
        assert s.waiting==0;
        Ticket a=new Ticket(),b=new Ticket(),c=new Ticket();
        s.begin(1);
        assert s.admit(a,false) && !s.admit(b,false) && !s.admit(c,false);
        s.begin(1);
        assert !s.admit(a,false) && s.admit(c,true) && s.admit(b,false);
        assert s.normal==1 && s.priority==1 && s.waiting==1;
        s.begin(1);
        // The reserved actor disappears. A later ticket can run on the next tick.
        assert !s.admit(c,false);
        s.begin(1);
        assert s.admit(c,false) && !s.admit(a,false);
        s.begin(1);
        assert s.admit(a,true) && s.admit(b,false);
        assert s.waiting==0 && s.normal==1 && s.priority==1;
        System.out.println("Distance, tier ceilings, FIFO fairness, bypass and expired reservations OK");
    }
}
