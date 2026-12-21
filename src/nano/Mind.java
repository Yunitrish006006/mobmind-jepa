package nano;

import java.util.Locale;
import java.util.UUID;

// No body state or learned neural weights here. Only a small, individual profile.
record Mind(String species, String lineage, int life, int temperament, int injuries,
            int heat, int falls, int attacks, String dimension, double x, double z,
            long when, float trace) {
    static Mind initial(String species,UUID uuid){
        return new Mind(species,uuid.toString(),1,uuid.hashCode(),0,0,0,0,"",0,0,0,0);
    }
    float caution(){return (temperament & 255)/255f;}
    float curiosity(){return ((temperament>>>8)&255)/255f;}
    float social(){return ((temperament>>>16)&255)/255f;}
    Mind hurt(String kind, String dim,double px,double pz,long now) {
        boolean fire=switch(kind){
            case "lava","onFire","inFire","hotFloor","campfire" -> true;
            default -> false;
        };
        return new Mind(species,lineage,life,temperament,injuries+1,
            Math.min(12,heat+(fire?1:0)), Math.min(12,falls+("fall".equals(kind)?1:0)),
            Math.min(12,attacks+("mob".equals(kind)||"player".equals(kind)?1:0)),
            dim,px,pz,now,1);
    }
    Mind successor(long now) {
        return new Mind(species,lineage,life+1,temperament,injuries,heat,falls,attacks,
            dimension,x,z,now,trace*.35f);
    }
    double echo(String dim,double px,double pz,long now) {
        if(trace==0 || !dimension.equals(dim) || now<when)return 0;
        double dx=px-x,dz=pz-z;
        return trace*Math.max(0,1-(now-when)/2400.0)/(1+dx*dx+dz*dz);
    }
    double aversion(){return 2+caution()*2+Math.min(injuries,12)*.12;}
    String info(){
        return String.format(Locale.ROOT,
            "lineage=%s life=%d traits=%06x injuries=%d heat=%d falls=%d attacks=%d trace=%.3f",
            lineage,life,temperament&0xffffff,injuries,heat,falls,attacks,trace);
    }
}
