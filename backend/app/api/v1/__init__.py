from fastapi import APIRouter

from app.api.v1 import (
    admin,
    agent,
    auth,
    diary,
    energy,
    favorites,
    kitchen,
    plan,
    profile,
    recipes,
    recommend,
    wechat,
)

router = APIRouter(prefix="/api/v1")
router.include_router(auth.router)
router.include_router(recipes.router)
router.include_router(recommend.router)
router.include_router(energy.router)
router.include_router(profile.router)
router.include_router(diary.router)
router.include_router(agent.router)
router.include_router(kitchen.router)
router.include_router(plan.router)
router.include_router(favorites.router)
router.include_router(wechat.router)
router.include_router(admin.router)
