package nano;

// Fixed point. Two 14-bit values fit in one persistent entity attachment.
// Updates are charged for active ticks, independently of the species decision interval.
record Needs(int hunger,int fatigue) {
    static final int MAX=12000;
    static final Needs FRESH=new Needs(0,0);
    Needs {
        hunger=Math.clamp(hunger,0,MAX);
        fatigue=Math.clamp(fatigue,0,MAX);
    }
    static Needs percent(int hunger,int fatigue){return new Needs(hunger*120,fatigue*120);}
    int pack(){return (hunger<<14)|fatigue;}
    static Needs unpack(int value){return new Needs(value>>>14,value&16383);}
    Needs advance(int ticks,int metabolism,int effort,boolean fleeing,boolean resting,boolean eating){
        if(ticks==0)return this;
        int energy=resting?-48:eating?0:effort+(fleeing?3:0);
        int appetite=eating?-180:metabolism+(fleeing?1:0);
        return new Needs(hunger+ticks*appetite,fatigue+ticks*energy);
    }
    Needs bite(){return new Needs(hunger-MAX/4,fatigue);}
}
