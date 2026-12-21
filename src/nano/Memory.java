package nano;

// Bounded per-animal history. No references to entities or hidden world state.
final class Memory {
    static final byte PAIN=1, DANGER=2, FOOD=3;
    private final double[] x,z;
    private final int[] time;
    private final byte[] kind;
    private int cursor;
    Memory(int capacity){
        x=new double[capacity];z=new double[capacity];time=new int[capacity];kind=new byte[capacity];
    }
    void clear(){java.util.Arrays.fill(kind,(byte)0);cursor=0;}
    void put(byte type,double px,double pz,int now){
        int i=recent(type,now);
        if(i<0 || (type==PAIN && Math.hypot(x[i]-px,z[i]-pz)>1.5)) {
            i=cursor;cursor=(cursor+1)%kind.length;
        }
        kind[i]=type;time[i]=now;x[i]=px;z[i]=pz;
    }
    int recent(byte type,int now){
        int ttl=type==PAIN?600:type==DANGER?40:20;
        int best=-1;
        for(int i=0;i<kind.length;i++)
            if(kind[i]==type && now-time[i]<=ttl && (best<0 || time[i]>time[best])) best=i;
        return best;
    }
    double bearing(int i,double px,double pz){return Math.toDegrees(Math.atan2(px-x[i],z[i]-pz));}
    double cost(double px,double pz,int now){
        double penalty=0;
        for(int i=0;i<kind.length;i++)if(kind[i]==PAIN && now-time[i]<=600){
            double dx=px-x[i],dz=pz-z[i];
            penalty=Math.max(penalty,(1-(now-time[i])/600.0)/(1+dx*dx+dz*dz));
        }
        return penalty;
    }
}
