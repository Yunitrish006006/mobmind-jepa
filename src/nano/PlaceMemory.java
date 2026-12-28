package nano;

import java.util.HashMap;
import net.minecraft.core.BlockPos;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.entity.Mob;

// Server thread only. A site suggests a heading, never a live food or threat observation.
final class PlaceMemory {
    private final Mob mob;
    final Places.Mode mode;
    private Places places;
    private boolean hasDanger;
    private String detourDimension;
    private Places.Site checking;
    // Created only for reinforced food sites that survive a failed visit.
    private HashMap<Places.Site,Long> retries;
    private boolean dining;
    private Places.Site crossing;
    private int confirmAt,safeVisits;
    private int meals,hits,misses,rescanRays,rescanHits;
    private int sweepPitch;
    private BlockPos detourTarget;
    private long detourUntil;
    private long retryAfter;
    private double closest;
    private long progressAt;
    private int clearAt,escapes,interrupted,hunts,returns;
    private BlockPos flight;
    private String flightDim;
    private boolean hunting;

    PlaceMemory(Mob mob,Places.Mode mode){
        this.mob=mob;
        this.mode=mode;
        setPlaces(Lineages.places(mob));
    }
    private void setPlaces(Places next){
        places=next;
        if(retries!=null)retries.keySet().retainAll(next.sites());
        hasDanger=false;
        for(var site:next.sites())if(site.kind()==Places.Kind.HURT){hasDanger=true;break;}
        if(!hasDanger)detourTarget=null;
    }
    private void save(Places next){
        if(next==places)return;
        setPlaces(next);
        Lineages.savePlaces(mob,next);
    }
    private void visit(Places.Kind kind,BlockPos pos,String dim,long now){
        save(places.recordVisit(kind,dim,pos.getX(),pos.getY(),pos.getZ(),now,mode));
    }
    void hurt(String dim,long now){
        hits++;
        if(flight!=null){flight=null;interrupted++;}
        sweepPitch=0;
        crossing=null;
        detourTarget=null;
        visit(Places.Kind.HURT,mob.blockPosition(),dim,now);
        checking=null;
    }
    // Wait for late damage. One crossing can weaken a single old injury once.
    private void checkSafety(String dim,long now,boolean safe){
        if(mode!=Places.Mode.ADAPTIVE || !safe){
            crossing=null;
            return;
        }
        if(crossing!=null){
            if(!crossing.dimension().equals(dim))crossing=null;
            else if(mob.tickCount>=confirmAt && crossing.distanceSq(mob.getX(),mob.getZ())>2.25){
                Places next=places.contradict(crossing,now,mode);
                if(next!=places){
                    safeVisits++;
                    save(next);
                }
                crossing=null;
            }
            return;
        }
        for(var site:places.sites()){
            if(site.kind()==Places.Kind.HURT && site.dimension().equals(dim)
                && site.y()==mob.getBlockY() && site.distanceSq(mob.getX(),mob.getZ())<=1
                && now-site.tick()>2400 && site.weight(now,mode)>0){
                crossing=site;
                confirmAt=mob.tickCount+40;
                break;
            }
        }
    }
    void observe(ServerLevel level,BlockPos food,boolean ate,boolean safe){
        long now=level.getServer().overworld().getGameTime();
        String dim=level.dimension().identifier().toString();
        if(hasDanger)checkSafety(dim,now,safe);
        if(ate && !dining){
            meals++;
            visit(Places.Kind.FOOD,food,dim,now);
            retryAfter=0;
        }
        dining=ate;
        if(food!=null)checking=null;
    }
    void hunted(ServerLevel level){
        if(hunting)return;
        hunting=true;
        hunts++;
        visit(Places.Kind.HUNT,mob.blockPosition(),level.dimension().identifier().toString(),
            level.getServer().overworld().getGameTime());
        retryAfter=0;
    }
    void decided(ServerLevel level,boolean fled,boolean pursuing,boolean eating){
        if(!pursuing)hunting=false;
        if(!eating)dining=false;
        if(!fled && flight==null && !hasDanger)return;
        String dim=level.dimension().identifier().toString();
        long now=level.getServer().overworld().getGameTime();
        if(hasDanger)checkSafety(dim,now,!fled && !pursuing);
        if(fled){
            if(flight==null || !dim.equals(flightDim)){
                flight=mob.blockPosition();flightDim=dim;
            }
            clearAt=mob.tickCount+40;
        }else if(flight!=null && mob.tickCount>=clearAt){
            if(dim.equals(flightDim) && mob.onGround() && !mob.isInWater() && !pursuing
                && flight.distSqr(mob.blockPosition())>=16){
                visit(Places.Kind.SAFE,mob.blockPosition(),dim,now);
                escapes++;
            }
            flight=null;
        }
    }
    Places.Site refuge(ServerLevel level,double dx,double dz){
        if(places.sites().isEmpty())return null;
        var site=places.refuge(level.dimension().identifier().toString(),mob.getX(),mob.getBlockY(),mob.getZ(),
            level.getServer().overworld().getGameTime(),mode,dx,dz);
        if(site!=null)returns++;
        return site;
    }
    void ate(ServerLevel level,BlockPos food){
        if(dining)return;
        visit(Places.Kind.FOOD,food,level.dimension().identifier().toString(),level.getServer().overworld().getGameTime());
        meals++;dining=true;retryAfter=0;
    }
    void abandon(){flight=null;crossing=null;dining=hunting=false;interrupt();}
    int sweepPitch(){return sweepPitch;}
    Places.Site checkSite(){
        return mode==Places.Mode.ADAPTIVE && checking!=null && checking.distanceSq(mob.getX(),mob.getZ())<=16
            ?checking:null;
    }
    void scanned(Vision.Sight sight){
        sweepPitch=0;
        rescanRays+=sight.groundRays;
        if(sight.groundRays>0 && sight.food!=null)rescanHits++;
    }
    Places.Site recall(ServerLevel level,Places.Site emptySite){
        long now=level.getServer().overworld().getGameTime();
        if(places.sites().isEmpty() || now<retryAfter)return null;
        String dim=level.dimension().identifier().toString();
        var site=places.food(dim,mob.getX(),mob.getBlockY(),mob.getZ(),now,mode,retries);
        if(site!=null){
            // SEARCH found no food even underfoot. Never query a distant block.
            BlockPos here=mob.blockPosition();
            boolean underfoot=site.x()==here.getX() && site.z()==here.getZ()
                && (site.y()==here.getY() || site.y()==here.getY()-1);
            if(mob.onGround() && (underfoot || site==emptySite)){
                misses++;
                // Spend one search decision looking farther along the ground.
                // A blocked route or an expired record never arms this check.
                if(mode==Places.Mode.ADAPTIVE)sweepPitch=underfoot?12:8;
                save(places.contradict(site,now,mode));
                // Preserve the cooldown for the failed patch, not other known meals.
                if(mode!=Places.Mode.ADAPTIVE)retryAfter=now+80;
                else if(site.weight(now,mode)>1){
                    if(retries==null)retries=new HashMap<>();
                    retries.put(site.weaker(),now+80);
                }
                checking=null;
                return null;
            }
            double d=site.distanceSq(mob.getX(),mob.getZ());
            if(site!=checking || d+.25<closest){
                closest=d;
                progressAt=now;
            }else if(now-progressAt>=100){
                // A blocked route is not evidence that food disappeared.
                retryAfter=now+100;
                site=null;
            }
        }
        return checking=site;
    }
    void interrupt(){sweepPitch=0;checking=null;detourTarget=null;}
    boolean recalling(){return checking!=null || detourTarget!=null || sweepPitch>0;}
    boolean hasDanger(){return hasDanger;}
    boolean followingDetour(){return detourTarget!=null;}
    void reset(){abandon();retries=null;crossing=null;dining=false;retryAfter=0;}
    float detour(String dim,long now,float heading,BlockPos food){
        // Turning away from danger can take the visible patch outside the ray fan.
        // Retain only a short search waypoint. Never set Brain.food or authorize EAT.
        if(food!=null)detourTarget=null;
        if(detourTarget!=null && (now>=detourUntil || !dim.equals(detourDimension)
            || detourTarget.distSqr(mob.blockPosition())<=1 || detourTarget.distSqr(mob.blockPosition())>144))
            detourTarget=null;
        if(detourTarget!=null)
            heading=(float)Math.toDegrees(Math.atan2(mob.getX()-detourTarget.getX()-.5,detourTarget.getZ()+.5-mob.getZ()));
        BlockPos target=food!=null?food:detourTarget;
        double range=target!=null?Math.hypot(mob.getX()-target.getX()-.5,mob.getZ()-target.getZ()-.5)
            :checking!=null?Math.sqrt(checking.distanceSq(mob.getX(),mob.getZ())):0;
        float course=places.detour(dim,mob.getX(),mob.getBlockY(),mob.getZ(),now,mode,heading,range);
        if(course!=heading && food!=null){
            detourTarget=food;
            detourDimension=dim;
            detourUntil=now+120;
        }
        return course;
    }
    double cost(String dim,double x,double z,long now,boolean guided){
        return places.hazard(dim,x,mob.getBlockY(),z,now,mode,guided);
    }
    String info(){
        long now=((ServerLevel)mob.level()).getServer().overworld().getGameTime();
        long count=places.sites().stream().filter(s->s.weight(now,mode)>0).count();
        return " places="+count+" recall="+(detourTarget!=null?"detour":checking==null?"none":"food")+" misses="+misses
            +" rescan_rays="+rescanRays+" rescan_hits="+rescanHits
            +" escapes="+escapes+" interrupted_escapes="+interrupted+" hunts="+hunts+" refuge_uses="+returns
            +" safe_visits="+safeVisits+" learned_meals="+meals+" learned_hurts="+hits;
    }
}
