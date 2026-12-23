package nano;

// Two opportunities to inspect the rest of the horizon before wandering.
// This is a candidate generator, not a new sensor. One normal scan spans
// 120 degrees, with sparse samples inside that arc.
final class FoodSearch {
    static final boolean ENABLED="on".equals(System.getProperty("jepa.foodSearch"));
    private int phase;
    private float origin,remaining;

    void reset(){phase=0;}

    void observe(boolean searching,float yaw){
        if(!searching){reset();return;}
        phase=phase%8+1;
        if(phase==1)origin=yaw;
        if(phase==2){
            // Use the actual heading: JEPA can choose either side, or move.
            float delta=(float)Math.IEEEremainder(yaw-origin,360);
            remaining=(float)Math.IEEEremainder((delta<0?120:-120)-delta,360);
        }
    }

    // Replace wait and one side step on the first scan, only wait on the
    // second. Keep the ordinary forward candidate and all subsequent steps.
    float glance(int candidate){
        if(phase==1){
            if(candidate==1)return -120;
            if(candidate==3)return 120;
        }
        return phase==2 && candidate==3?remaining:0;
    }
}
