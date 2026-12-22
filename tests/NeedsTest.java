package nano;

import static nano.Goals.Goal.*;

public final class NeedsTest {
    public static void main(String[] args){
        Needs start=Needs.percent(60,70);
        assert Needs.unpack(start.pack()).equals(start);
        assert Needs.unpack(Needs.percent(100,100).pack()).equals(Needs.percent(100,100));
        Needs fast=start,slow=start;
        for(int i=0;i<20;i++)fast=fast.advance(5,3,2,false,false,false);
        for(int i=0;i<5;i++)slow=slow.advance(20,3,2,false,false,false);
        assert fast.equals(slow);
        assert fast.hunger()==7500 && fast.fatigue()==8600;
        Needs panic=start.advance(100,3,2,true,false,false);
        assert panic.fatigue()>fast.fatigue() && panic.hunger()>fast.hunger();
        assert start.advance(20000,3,2,false,false,false).equals(Needs.percent(100,100));
        assert start.advance(200,3,2,false,true,false).fatigue()==0;
        assert start.advance(60,3,2,false,false,true).hunger()==0;
        assert start.bite().hunger()==4200 && Needs.FRESH.bite().equals(Needs.FRESH);
        Goals g=new Goals();
        assert g.choose(Needs.FRESH,false,true,false,false,0,false,false,0,1)==EXPLORE;
        assert g.choose(Needs.FRESH,false,true,false,true,0,false,false,1,1)==GROUP;
        assert g.choose(Needs.FRESH,false,true,false,false,900,false,false,1,1)==RETURN;
        assert g.choose(Needs.percent(100,0),false,true,false,false,0,false,false,1,1)==SEARCH;
        assert g.choose(Needs.percent(100,0),false,true,false,false,0,true,false,1,1)==FORAGE;
        assert g.choose(Needs.percent(100,100),false,true,false,false,0,true,true,1,1)==EAT;
        assert g.runner==REST && g.score>g.second;
        assert g.choose(Needs.percent(100,100),true,false,true,true,900,true,true,1,1)==FLEE;
        assert g.choose(Needs.percent(0,100),false,true,true,false,0,false,false,1,1)==REST;
        assert g.choose(Needs.percent(0,21),false,true,false,false,0,false,false,1,1)==REST;
        assert g.choose(Needs.percent(0,19),false,true,false,false,0,false,false,1,1)==EXPLORE;
        assert g.choose(Needs.percent(100,60),false,true,true,false,0,false,false,1,1)==PURSUE;
        assert g.choose(Needs.percent(100,100),false,false,false,false,0,true,true,1,1)!=REST;
        assert g.best!=EAT;
        assert g.choose(Needs.percent(50,0),false,true,false,false,0,true,true,1,1)==EAT;
        assert g.choose(Needs.percent(16,0),false,true,false,false,0,true,true,1,1)==EAT;
        assert g.choose(Needs.percent(14,0),false,true,false,false,0,true,true,1,1)==EXPLORE;
        assert g.choose(Needs.percent(100,0),false,true,false,false,0,true,true,1,1)==EAT;
        assert g.choose(Needs.percent(90,0),false,true,false,false,0,false,false,1,1)==SEARCH;
        g.choose(Needs.percent(100,100),true,false,false,false,0,false,false,1,1);
        g.offer(SIT,185);
        assert g.best==FLEE && g.runner==SIT;
        g.choose(Needs.percent(0,100),false,true,false,false,0,false,false,1,1);
        g.offer(COMBAT,90);
        assert g.best==REST && g.runner==COMBAT;
        g.choose(Needs.FRESH,false,true,false,false,0,false,false,1,1);
        g.offer(FOLLOW_PARENT,82);
        assert g.best==FOLLOW_PARENT;
        assert g.choose(Needs.FRESH,false,true,false,false,0,false,false,1,1)==EXPLORE;
        // A single dispatch survives the normal range trigger. Higher
        // priorities may still interrupt it without the caller reissuing it.
        for(int distance:new int[]{0,4,100,121,400})
            assert g.choose(Needs.FRESH,false,true,false,false,distance,false,false,0,1,TRAVEL)==TRAVEL;
        assert g.choose(Needs.FRESH,true,false,false,false,400,false,false,0,1,TRAVEL)==FLEE;
        assert g.choose(Needs.percent(45,0),false,true,false,false,400,false,false,0,1,TRAVEL)==SEARCH;
        assert g.choose(Needs.percent(0,60),false,true,false,false,400,false,false,0,1,TRAVEL)==REST;
        assert g.choose(Needs.FRESH,false,true,false,false,0,false,false,0,1,TRAVEL)==TRAVEL;
        g.offer(TEMPT,150);
        assert g.best==TEMPT;
        assert g.choose(Needs.FRESH,false,true,false,false,81,false,false,0,1,RETURN)==RETURN;
        assert g.choose(Needs.FRESH,false,true,false,false,1,false,false,0,1)==EXPLORE;
        System.out.println("Native task priority, emergency interruption and release OK");
        System.out.println("Needs bounds, body round-trip, timing, competition, interruption and recovery OK");
    }
}
