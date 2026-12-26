package nano;

// A short change of viewpoint at an obstacle. Only the hunter's own pose and
// the three horizontal rays shared by all vision tiers enter this state.
final class HuntSearch {
    static final boolean ENABLED="on".equals(System.getProperty("jepa.huntSearch"));
    private double startX,startZ;
    private float origin,side,heading,glance;
    private int steps,cooldown;

    void reset(){steps=cooldown=0;glance=0;}

    private static boolean open(float[] obs,int ray){
        return obs[8*ray]>.25f && obs[8*ray+4]==0 && obs[8*ray+5]==0;
    }

    // Keep the ordinary wait and jump options while moving. Once clear,
    // suggest turning in place to sample between the sparse forward rays.
    boolean move(boolean searching,float[] obs,float yaw,double x,double z){
        glance=0;
        if(!searching){reset();return false;}
        if(cooldown>0){cooldown--;return false;}
        if(steps==0){
            if(obs[58]!=1 || obs[56]>.16f || !(open(obs,5) || open(obs,9)))return false;
            origin=yaw;
            side=open(obs,5) && (!open(obs,9) || obs[40]>obs[72])?-60:60;
            startX=x;startZ=z;
        }else{
            // Movement can slide along a block, and the planner can take
            // either flank. Use actual lateral progress in the original frame.
            double angle=Math.toRadians(origin);
            double lateral=(startX-x)*Math.cos(angle)+(startZ-z)*Math.sin(angle);
            if(Math.abs(lateral)>=1){
                side=Math.copySign(60f,(float)lateral);
                glance=(float)Math.IEEEremainder(origin-side/2-yaw,360);
                heading=origin;
                steps=0;cooldown=5;
                return true;
            }
            if(steps>=3 || !open(obs,7) || Math.abs(Math.IEEEremainder(yaw-origin-side,360))>75){
                steps=0;cooldown=5;
                return false;
            }
        }
        heading=origin+side;
        steps++;
        return true;
    }

    float heading(){return heading;}
    float glance(){return glance;}
}
