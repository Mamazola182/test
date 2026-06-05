"""Todo tests."""

import pytest
from httpx import AsyncClient

from tests.conftest import fake_redis


async def get_auth_token(client: AsyncClient, email: str = "todo@example.com") -> str:
    """Helper to register and get auth token."""
    response = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "password123"},
    )
    return response.json()["access_token"]


@pytest.mark.asyncio
async def test_create_todo(client: AsyncClient):
    """Test creating a new todo."""
    token = await get_auth_token(client, "create@example.com")

    response = await client.post(
        "/api/v1/todos",
        json={"title": "Test Todo", "description": "A test todo item"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 201
    data = response.json()
    assert data["title"] == "Test Todo"
    assert data["description"] == "A test todo item"
    assert data["completed"] is False


@pytest.mark.asyncio
async def test_get_todos(client: AsyncClient):
    """Test getting todo list."""
    token = await get_auth_token(client, "list@example.com")

    # Create a todo first
    await client.post(
        "/api/v1/todos",
        json={"title": "List Todo"},
        headers={"Authorization": f"Bearer {token}"},
    )

    # Get todos
    response = await client.get(
        "/api/v1/todos",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 200
    data = response.json()
    assert "items" in data
    assert "total" in data
    assert len(data["items"]) >= 1


@pytest.mark.asyncio
async def test_update_todo(client: AsyncClient):
    """Test updating a todo."""
    token = await get_auth_token(client, "update@example.com")

    # Create a todo
    create_response = await client.post(
        "/api/v1/todos",
        json={"title": "Update Me"},
        headers={"Authorization": f"Bearer {token}"},
    )
    todo_id = create_response.json()["id"]

    # Update it
    response = await client.put(
        f"/api/v1/todos/{todo_id}",
        json={"title": "Updated Title", "completed": True},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["title"] == "Updated Title"


@pytest.mark.asyncio
async def test_delete_todo(client: AsyncClient):
    """Test deleting a todo."""
    token = await get_auth_token(client, "delete@example.com")

    # Create a todo
    create_response = await client.post(
        "/api/v1/todos",
        json={"title": "Delete Me"},
        headers={"Authorization": f"Bearer {token}"},
    )
    todo_id = create_response.json()["id"]

    # Delete it
    response = await client.delete(
        f"/api/v1/todos/{todo_id}",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 204


@pytest.mark.asyncio
async def test_get_single_todo(client: AsyncClient):
    """Test getting a single todo by ID."""
    token = await get_auth_token(client, "single@example.com")

    # Create a todo
    create_response = await client.post(
        "/api/v1/todos",
        json={"title": "Single Todo", "description": "Get me"},
        headers={"Authorization": f"Bearer {token}"},
    )
    todo_id = create_response.json()["id"]

    # Get it
    response = await client.get(
        f"/api/v1/todos/{todo_id}",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["title"] == "Single Todo"


@pytest.mark.asyncio
async def test_todo_access_isolated_between_users(client: AsyncClient):
    """A user must not be able to access another user's todo."""
    owner_token = await get_auth_token(client, "owner@example.com")
    intruder_token = await get_auth_token(client, "intruder@example.com")

    create_response = await client.post(
        "/api/v1/todos",
        json={"title": "Private Todo", "description": "Secret"},
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    todo_id = create_response.json()["id"]

    get_response = await client.get(
        f"/api/v1/todos/{todo_id}",
        headers={"Authorization": f"Bearer {intruder_token}"},
    )
    assert get_response.status_code == 404

    update_response = await client.put(
        f"/api/v1/todos/{todo_id}",
        json={"title": "Hacked"},
        headers={"Authorization": f"Bearer {intruder_token}"},
    )
    assert update_response.status_code == 404

    delete_response = await client.delete(
        f"/api/v1/todos/{todo_id}",
        headers={"Authorization": f"Bearer {intruder_token}"},
    )
    assert delete_response.status_code == 404


@pytest.mark.asyncio
async def test_update_todo_preserves_unset_fields_and_allows_false_completion(
    client: AsyncClient,
):
    """Todo updates should not clear omitted fields and must allow false."""
    token = await get_auth_token(client, "update-flags@example.com")

    create_response = await client.post(
        "/api/v1/todos",
        json={"title": "Original Title", "description": "Keep me"},
        headers={"Authorization": f"Bearer {token}"},
    )
    todo_id = create_response.json()["id"]

    title_update_response = await client.put(
        f"/api/v1/todos/{todo_id}",
        json={"title": "Updated Title"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert title_update_response.status_code == 200
    title_update_data = title_update_response.json()
    assert title_update_data["title"] == "Updated Title"
    assert title_update_data["description"] == "Keep me"
    assert title_update_data["completed"] is False

    completed_true_response = await client.put(
        f"/api/v1/todos/{todo_id}",
        json={"completed": True},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert completed_true_response.status_code == 200
    assert completed_true_response.json()["completed"] is True

    completed_false_response = await client.put(
        f"/api/v1/todos/{todo_id}",
        json={"completed": False},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert completed_false_response.status_code == 200
    assert completed_false_response.json()["completed"] is False


@pytest.mark.asyncio
async def test_todo_list_cache_is_user_specific_and_invalidated(client: AsyncClient):
    """Todo list cache should be keyed by user and invalidated on mutations."""
    token = await get_auth_token(client, "cache@example.com")

    me_response = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )
    user_id = me_response.json()["id"]

    first_list_response = await client.get(
        "/api/v1/todos",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert first_list_response.status_code == 200
    assert first_list_response.json()["items"] == []

    cached_keys = [
        key
        for key in fake_redis.storage
        if key.startswith(f"todos:list:{user_id}:")
    ]
    assert len(cached_keys) == 1
    assert cached_keys[0].endswith(":v0")

    await client.post(
        "/api/v1/todos",
        json={"title": "Cached Todo"},
        headers={"Authorization": f"Bearer {token}"},
    )

    second_list_response = await client.get(
        "/api/v1/todos",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert second_list_response.status_code == 200
    assert len(second_list_response.json()["items"]) == 1

    refreshed_keys = [
        key
        for key in fake_redis.storage
        if key.startswith(f"todos:list:{user_id}:")
    ]
    assert any(key.endswith(":v1") for key in refreshed_keys)
