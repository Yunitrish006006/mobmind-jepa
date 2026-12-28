package nano;

import static nano.Places.Kind.*;
import static nano.Places.Mode.*;

public class PlacesTest {
    public static void main(String[] args){
        String dim="minecraft:overworld";
        var first=Places.EMPTY.recordVisit(FOOD,dim,0,63,0,100,ADAPTIVE);
        var site=first.food(dim,1,64,1,101,ADAPTIVE);
        assert site!=null && site.strength()==1;
        assert first.food("minecraft:the_nether",1,64,1,101,ADAPTIVE)==null;
        assert first.food(dim,1,70,1,101,ADAPTIVE)==null;
        assert first.food(dim,25,64,1,101,ADAPTIVE)==null;
        assert first.food(dim,1,64,1,99,ADAPTIVE)==null;
        assert first.food(dim,1,64,1,101,OFF)==null;
        assert first.food(dim,1,64,1,100+Places.DAY,ADAPTIVE)==null;
        assert first.contradict(site,105,ADAPTIVE)==Places.EMPTY;
        assert first.contradict(site,105,PLACES)==first;
        assert first.recordVisit(HURT,dim,0,63,0,101,OFF)==first;
        var places=first.recordVisit(FOOD,dim,0,63,0,110,PLACES);
        assert places.sites().size()==1 && places.sites().getFirst().strength()==1;

        var learned=first;
        for(int i=1;i<=8;i++)learned=learned.recordVisit(FOOD,dim,0,63,0,100+i,ADAPTIVE);
        var strong=learned.sites().getFirst();
        assert strong.strength()==4 && site.strength()==1 && learned.sites().size()==1;
        var weaker=learned.contradict(strong,110,ADAPTIVE).sites().getFirst();
        assert weaker.strength()==3 && weaker.tick()==strong.tick();
        assert learned.food(dim,1,64,1,108+Places.DAY,PLACES)==null;
        assert learned.food(dim,1,64,1,108+Places.DAY,ADAPTIVE)!=null;
        var revisited=learned.recordVisit(FOOD,dim,0,63,0,120,PLACES);
        assert revisited.sites().getFirst().strength()==4;
        var switched=learned.recordVisit(HURT,dim,8,64,8,120+Places.DAY,PLACES);
        assert switched.food(dim,1,64,1,121+Places.DAY,ADAPTIVE)!=null;
        assert switched.food(dim,1,64,1,121+Places.DAY,PLACES)==null;
        // A confirmed miss suppresses only that location, including its weakened copy.
        var choices=learned.contradict(strong,110,ADAPTIVE).recordVisit(FOOD,dim,6,63,0,111,ADAPTIVE);
        assert choices.food(dim,.5,64,.5,112,ADAPTIVE).x()==0;
        var retries=new java.util.HashMap<Places.Site,Long>();
        retries.put(strong.weaker(),190L);
        var second=choices.food(dim,.5,64,.5,112,ADAPTIVE,retries);
        assert second.x()==6;
        retries.put(second,200L);
        assert choices.food(dim,.5,64,.5,189,ADAPTIVE,retries)==null;
        assert choices.food(dim,.5,64,.5,190,ADAPTIVE,retries).x()==0;
        var foreign=new Places.Site(FOOD,"other",0,63,0,100,1);
        assert choices.food(dim,.5,64,.5,112,ADAPTIVE,java.util.Map.of(foreign,190L)).x()==0;
        var crowded=learned;
        for(int i=1;i<=Places.LIMIT;i++)
            crowded=crowded.recordVisit(HURT,dim,10*i,64,0,200+i,ADAPTIVE);
        assert crowded.sites().size()==Places.LIMIT && crowded.sites().contains(strong);
        assert crowded.hazard(dim,10.5,64,.5,300,ADAPTIVE,false)==0; // weakest evicted
        double danger=crowded.hazard(dim,20.5,64,.5,300,ADAPTIVE,false);
        assert danger>.9 && danger>crowded.hazard(dim,22,64,.5,300,ADAPTIVE,false);
        assert crowded.hazard(dim,20.5,64,.5,300,PLACES,false)>0;
        assert crowded.hazard(dim,20.5,64,.5,300,OFF,false)==0;
        assert crowded.hazard("other",20.5,64,.5,300,ADAPTIVE,false)==0;
        assert crowded.hazard(dim,20.5,64,.5,300+Places.DAY,ADAPTIVE,false)==0;
        assert Math.abs(crowded.hazard(dim,20.5,64,.5,300,ADAPTIVE,true)-danger)<1e-12;
        assert crowded.hazard(dim,22,64,.5,300,ADAPTIVE,true)>0;
        assert crowded.hazard(dim,22.75,64,.5,300,ADAPTIVE,true)==0;
        assert crowded.hazard(dim,22.75,64,.5,300,ADAPTIVE,false)>0;
        assert crowded.hazard(dim,20.5,64,.5,300,OFF,true)==0;
        // A remembered danger lies directly north of the cow, between it and food.
        assert crowded.detour(dim,20.5,64,2.1,300,ADAPTIVE,180,6)!=180;
        assert crowded.detour(dim,20.5,64,2.1,300,ADAPTIVE,180,1)==180;
        assert crowded.detour(dim,20.5,64,2.1,300,ADAPTIVE,0,6)==0;
        assert crowded.detour(dim,20.5,64,2.1,300,OFF,180,6)==180;
        // A walker on the tangent must gain nothing by turning another 60
        // degrees away. Turning inward still carries an immediate penalty.
        double x=20.5,z=3.5,step=1.4;
        double turn=Math.toRadians(crowded.detour(dim,x,64,z,300,ADAPTIVE,180,6));
        assert crowded.hazard(dim,x-Math.sin(turn)*step,64,z+Math.cos(turn)*step,300,ADAPTIVE,true)==0;
        assert crowded.hazard(dim,x,64,z-step,300,ADAPTIVE,true)>0;
        assert crowded.detour(dim,x,64,z,300+Places.DAY,ADAPTIVE,180,6)==180;
        assert crowded.detour("other",x,64,z,300,ADAPTIVE,180,6)==180;
        assert crowded.detour(dim,x,70,z,300,ADAPTIVE,180,6)==180;
        assert crowded.detour(dim,x,64,10,300,ADAPTIVE,180,12)==180;
        var success=Places.EMPTY.recordVisit(SAFE,dim,6,64,1,100,ADAPTIVE);
        assert success.food(dim,0,64,0,101,ADAPTIVE)==null;
        var refuge=success.refuge(dim,.5,64,.5,101,ADAPTIVE,1,0);
        assert refuge!=null && refuge.kind()==SAFE;
        assert success.refuge(dim,.5,64,.5,101,ADAPTIVE,-1,0)==null;
        assert success.refuge(dim,.5,64,.5,101,ADAPTIVE,0,1)==null;
        assert success.refuge(dim,.5,64,.5,101,ADAPTIVE,0,0)==null;
        assert success.refuge(dim,.5,64,.5,101,OFF,1,0)==null;
        assert success.refuge("other",.5,64,.5,101,ADAPTIVE,1,0)==null;
        assert success.refuge(dim,.5,64,.5,100+Places.DAY,ADAPTIVE,1,0)==null;
        assert success.refuge(dim,-8,64,.5,101,ADAPTIVE,1,0)==null;
        assert success.recordVisit(HURT,dim,6,64,1,104,ADAPTIVE)
            .refuge(dim,.5,64,.5,105,ADAPTIVE,1,0)==null;
        var hunt=success.recordVisit(HUNT,dim,2,64,1,103,ADAPTIVE);
        var prey=hunt.food(dim,.5,64,.5,104,ADAPTIVE);
        assert prey.kind()==HUNT && hunt.contradict(prey,105,ADAPTIVE).equals(success);
        assert Places.EMPTY.sites().isEmpty();
        System.out.println("Place confidence, expiry, bounds, modes, isolation and eviction OK");
    }
}
