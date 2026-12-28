package nano;

// One body's food reserve and breeding cooldown. The reserve
// uses the same fixed-point units as hunger. Only actual relief earns credit.
record Nutrition(int reserve,long readyAt) {
    static final int MAX=Needs.MAX, COST=MAX/2, COOLDOWN=6000;
    static final Nutrition EMPTY=new Nutrition(0,0);

    Nutrition gain(int actual){
        if(actual<=0 || reserve==MAX)return this;
        return new Nutrition(reserve+Math.min(actual,MAX-reserve),readyAt);
    }
    boolean ready(long now){return reserve>=COST && now>=readyAt;}
    Nutrition spent(long now){
        if(!ready(now))return this;
        return new Nutrition(reserve-COST,now+COOLDOWN);
    }
}
